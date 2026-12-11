"""Hunt-creation input handling: the !hunt argument parser and POST /api/hunts
body validation. Helpers are uniquely named and local to this file (the parallel
runner shards by file).
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_cog, make_ctx, make_web_app, start_patches, stop_patches


@pytest.fixture(autouse=True)
def _no_organiser_reminder():
    """Mock guilds would send organiser_reminder to the real settings DB."""
    with patch("bot.core.role_gate.organiser_reminder", return_value=None):
        yield


# --------------------------------------------------------------- bang command
def _hunt_cog():
    cog = make_cog()
    cog.check_is_bot_channel = AsyncMock(return_value=True)
    cog.get_guild_data = lambda ctx: MagicMock(id=1)
    cog.create_hunt = AsyncMock()
    return cog


async def _run_hunt(cog, arg):
    from bot.cogs.puzzles import Puzzles
    ctx = make_ctx()
    with patch("bot.cogs.puzzles.HuntJsonDb") as hdb:
        hdb.check_duplicates.return_value = False
        await Puzzles.hunt.callback(cog, ctx, arg=arg)
    return cog.create_hunt.call_args


@pytest.mark.asyncio
async def test_hunt_parses_name_url_and_role():
    cog = _hunt_cog()
    args, kwargs = await _run_hunt(cog, "mystery:https://h/, Team A")
    assert args[1] == "mystery"
    assert args[2] == "https://h/"
    assert args[3] == "Team A"
    assert "layout_mode" not in kwargs   # the forum layout option is gone


# ------------------------------------------------------------------- web API
@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.create_hunt = AsyncMock(
        return_value=MagicMock(uid="U9", channel_id=0)  # channel_id=0 → skip welcome
    )
    cog.send_initial_hunt_channel_messages = AsyncMock()

    app = make_web_app("actions", cog=cog)

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions.data.get_guilds_map",
              AsyncMock(return_value={5: {"guild_snowflake": "123"}})),
        patch("bot.web.actions.require_admin", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
    ]
    start_patches(patches)
    try:
        yield app, cog
    finally:
        stop_patches(patches)


def _body(**extra):
    body = {"guild_id": 5, "name": "H", "url": "https://h/", "start_timestamp": 0}
    body.update(extra)
    return body


@pytest.mark.asyncio
async def test_web_create_hunt_rejects_layout_mode_as_unknown_key(web):
    # The forum layout option is gone: a client still sending layout_mode is
    # refused before any Discord/Sheets work, not silently ignored.
    app, cog = web
    client = app.test_client()
    resp = await client.post("/api/hunts", json=_body(layout_mode="forum"))
    assert resp.status_code == 400
    body = await resp.get_json()
    assert body["error"] == "bad_keys"
    assert body["unknown"] == ["layout_mode"]
    cog.service.create_hunt.assert_not_awaited()


@pytest.mark.asyncio
class TestCreateHuntRejectsBadStartTimestamp:
    """#35: a malformed start_timestamp must be rejected before any Discord/
    Sheets resources are created, not raise deep inside service.create_hunt
    after the role/category/channels/spreadsheet already exist."""

    async def test_rejects_string_timestamp(self, web):
        app, cog = web
        client = app.test_client()
        resp = await client.post("/api/hunts", json=_body(start_timestamp="1720000000"))
        assert resp.status_code == 400
        assert (await resp.get_json())["error"] == "bad_start_timestamp"
        cog.service.create_hunt.assert_not_awaited()

    async def test_rejects_null_timestamp(self, web):
        app, cog = web
        client = app.test_client()
        resp = await client.post("/api/hunts", json=_body(start_timestamp=None))
        assert resp.status_code == 400
        cog.service.create_hunt.assert_not_awaited()

    async def test_rejects_out_of_range_timestamp(self, web):
        app, cog = web
        client = app.test_client()
        resp = await client.post("/api/hunts", json=_body(start_timestamp=10**20))
        assert resp.status_code == 400
        cog.service.create_hunt.assert_not_awaited()

    async def test_accepts_int_timestamp(self, web):
        app, cog = web
        client = app.test_client()
        resp = await client.post("/api/hunts", json=_body(start_timestamp=1720000000))
        assert resp.status_code == 200
        cog.service.create_hunt.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_hunt_passes_team_name(web):
    app, cog = web
    resp = await app.test_client().post("/api/hunts", json=_body(team_name="QD"))
    assert resp.status_code == 200
    assert cog.service.create_hunt.await_args.kwargs["team_name"] == "QD"


@pytest.mark.asyncio
async def test_create_hunt_rejects_long_team_name(web):
    app, cog = web
    resp = await app.test_client().post("/api/hunts", json=_body(team_name="x" * 151))
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_value", "field": "team_name"}
    cog.service.create_hunt.assert_not_awaited()


# ------------------------------------------------------- team name (Discord)
@pytest.mark.asyncio
async def test_hunt_command_saves_suggested_team_name():
    """!hunt has no dialog: it saves the server's last team name as it is."""
    from bot.cogs.puzzles import Puzzles
    cog = make_cog()
    cog.check_available_space = AsyncMock(return_value=True)
    cog.get_guild_data = lambda ctx: MagicMock(id=7)
    cog.service.create_hunt = AsyncMock(return_value=MagicMock(role_id=1, channel_id=0))
    cog.bot = MagicMock()
    with patch("bot.cogs.puzzles.HuntJsonDb") as hdb, \
         patch("bot.core.notifier.DiscordNotifier") as notifier:
        hdb.latest_team_name.return_value = "QD"
        notifier.return_value.welcome = AsyncMock()
        await Puzzles.create_hunt(cog, make_ctx(), "H", "https://h/")
    hdb.latest_team_name.assert_called_once_with(7)
    assert cog.service.create_hunt.await_args.kwargs["team_name"] == "QD"


def _team_cog():
    hunt = MagicMock()
    hunt.name = "H"
    cog = make_cog(hunt=hunt)
    cog.get_channel_type = lambda ctx: "Hunt"
    cog.service.update_hunt_settings = AsyncMock()
    cog.service.notifier.refresh_info = AsyncMock()
    return cog, hunt


@pytest.mark.asyncio
async def test_set_team_sets_and_refreshes_pin():
    from bot.cogs.puzzles import Puzzles
    cog, hunt = _team_cog()
    ctx = make_ctx()
    await Puzzles.set_team.callback(cog, ctx, arg="Quarantined Decrypters")
    cog.service.update_hunt_settings.assert_awaited_once_with(
        hunt, team_name="Quarantined Decrypters")
    cog.service.notifier.refresh_info.assert_awaited_once_with(ctx.guild, hunt)
    ctx.send.assert_awaited_once_with(
        ":white_check_mark: Team name for hunt H is now **Quarantined Decrypters**")


@pytest.mark.asyncio
async def test_set_team_no_arg_clears():
    from bot.cogs.puzzles import Puzzles
    cog, hunt = _team_cog()
    ctx = make_ctx()
    await Puzzles.set_team.callback(cog, ctx)
    cog.service.update_hunt_settings.assert_awaited_once_with(hunt, team_name=None)
    ctx.send.assert_awaited_once_with(":white_check_mark: Cleared the team name for hunt H")


@pytest.mark.asyncio
async def test_set_team_too_long_refuses():
    from bot.cogs.puzzles import Puzzles
    from bot.core.team_name import TeamNameTooLong
    cog, hunt = _team_cog()
    cog.service.update_hunt_settings = AsyncMock(side_effect=TeamNameTooLong("too long"))
    ctx = make_ctx()
    await Puzzles.set_team.callback(cog, ctx, arg="x" * 151)
    cog.service.notifier.refresh_info.assert_not_awaited()
    ctx.send.assert_awaited_once_with(":x: Team names can be at most 150 characters.")
