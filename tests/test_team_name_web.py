"""Team name on a hunt, web side: settings PATCH, hunt_to_json, the extension's
team labeller, and the New hunt form's suggestion on /api/guilds."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import make_hunt, make_hunt_ctx, make_web_app, start_patches, stop_patches


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.update_hunt_settings = AsyncMock()
    cog.service.notifier.refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog, get_guild=MagicMock())
    hunt = make_hunt(id=10, uid="U1", name="H")
    hdb = MagicMock()
    hdb.get_by_attr.return_value = hunt
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions.require_admin", AsyncMock(return_value=None)),
        patch("bot.web.actions._visible_hunt_by_uid",
              AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.puzzles_cog", return_value=cog),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.web.actions._notify_board"),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, hunt=hunt)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_settings_patch_sets_team_name(web):
    resp = await web.client.patch("/api/hunts/U1/settings", json={"team_name": "QD"})
    assert resp.status_code == 200
    web.cog.service.update_hunt_settings.assert_awaited_once_with(web.hunt, team_name="QD")


@pytest.mark.asyncio
async def test_settings_patch_null_clears(web):
    resp = await web.client.patch("/api/hunts/U1/settings", json={"team_name": None})
    assert resp.status_code == 200
    web.cog.service.update_hunt_settings.assert_awaited_once_with(web.hunt, team_name=None)


@pytest.mark.asyncio
async def test_settings_patch_absent_keeps(web):
    resp = await web.client.patch("/api/hunts/U1/settings", json={"puzzle_prefix": "p"})
    assert resp.status_code == 200
    web.cog.service.update_hunt_settings.assert_awaited_once_with(web.hunt, puzzle_prefix="p")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["x" * 151, 5])
async def test_settings_patch_rejects_long_and_non_string(web, bad):
    resp = await web.client.patch("/api/hunts/U1/settings", json={"team_name": bad})
    assert resp.status_code == 400
    assert await resp.get_json() == {"error": "bad_value", "field": "team_name"}
    web.cog.service.update_hunt_settings.assert_not_awaited()


def test_hunt_to_json_carries_team_name():
    from bot.web.data import hunt_to_json
    row = {"uid": "U", "name": "H", "url": "", "archived": 0, "guild_id": 5,
           "start_time": None, "solve_time": None}
    assert hunt_to_json({**row, "team_name": "QD"}, {})["team_name"] == "QD"
    assert hunt_to_json({**row, "team_name": None}, {})["team_name"] is None


def test_labeller_team_name_wins_on_shared_guild():
    """Two hunts on one server: the named one is labelled by its team name, the
    other by its gating role as today."""
    from bot.web.api import _team_labeller
    rows = [{"guild_id": 5, "role_id": 1, "team_name": "QD"},
            {"guild_id": 5, "role_id": 2, "team_name": None}]
    guilds = {5: {"guild_name": "Main", "guild_snowflake": "123"}}
    role = MagicMock()
    role.name = "MIT Solvers"
    bot = MagicMock()
    bot.get_guild.return_value.get_role.return_value = role
    with patch("bot.web.api.bot_app", return_value=SimpleNamespace(bot=bot)):
        team = _team_labeller(rows, guilds)
        assert team(rows[0]) == "QD"
        assert team(rows[1]) == "MIT Solvers"


def test_labeller_team_name_wins_on_own_guild():
    from bot.web.api import _team_labeller
    rows = [{"guild_id": 5, "role_id": 1, "team_name": "QD"}]
    team = _team_labeller(rows, {5: {"guild_name": "Main", "guild_snowflake": "123"}})
    assert team(rows[0]) == "QD"


@pytest.mark.asyncio
async def test_guilds_carry_team_name_suggestion():
    app = make_web_app("api", cog=MagicMock())
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({"123": {}}, {}))),
        patch("bot.web.api.user_can_manage", AsyncMock(return_value=True)),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={5: {"guild_snowflake": "123", "guild_name": "Main"}})),
        patch("bot.web.api.HuntJsonDb"),
        patch("bot.web.api.role_gate.tier_is_pinned", return_value=True),
    ]
    mocks = start_patches(patches)
    mocks[4].latest_team_name.return_value = "QD"
    try:
        resp = await app.test_client().get("/api/guilds")
        body = await resp.get_json()
    finally:
        stop_patches(patches)
    assert body["guilds"][0]["team_name_suggestion"] == "QD"
    mocks[4].latest_team_name.assert_called_once_with(5)


@pytest.mark.asyncio
async def test_guilds_team_name_lookup_runs_off_the_event_loop():
    """The suggestion is a sync DB read; on the loop it would hold up every
    other dashboard request while it ran, so it goes to a worker thread."""
    app = make_web_app("api", cog=MagicMock())
    threaded = []

    async def fake_to_thread(fn, *args):
        threaded.append((fn, args))
        return fn(*args)

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({"123": {}}, {}))),
        patch("bot.web.api.user_can_manage", AsyncMock(return_value=True)),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={5: {"guild_snowflake": "123", "guild_name": "Main"}})),
        patch("bot.web.api.HuntJsonDb"),
        patch("bot.web.api.role_gate.tier_is_pinned", return_value=True),
        patch("bot.web.api.asyncio.to_thread", fake_to_thread),
    ]
    mocks = start_patches(patches)
    mocks[4].latest_team_name.return_value = "QD"
    try:
        body = await (await app.test_client().get("/api/guilds?admin=1")).get_json()
    finally:
        stop_patches(patches)
    assert body["guilds"][0]["team_name_suggestion"] == "QD"
    assert threaded == [(mocks[4].latest_team_name, (5,))]
