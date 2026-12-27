"""The Hunt admin routes: what they return, who reaches them, what they change."""
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.role_gate import ADMIN_ROLES
from bot.utils import config
from bot.web import create_app
from tests.conftest import make_hunt

ROOT_ID, OTHER_ID = 111, 5
SNOWFLAKE = 123456789012345678
HUB_SNOWFLAKE = 223456789012345678
ELSEWHERE_SNOWFLAKE = 323456789012345678
HUB_ROLE = 77


def _role(rid, name, members=2):
    r = MagicMock()
    r.id, r.name = rid, name
    r.members = [SimpleNamespace(bot=False)] * members + [SimpleNamespace(bot=True)]
    return r


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(config, "web_session_secret", "x" * 40)
    monkeypatch.setattr(config, "web_oauth_redirect_uri", "https://dash.test/api/auth/callback")
    monkeypatch.setattr(config, "web_google_oauth_client_id", "")
    monkeypatch.setattr(config, "web_google_oauth_client_secret", "")
    monkeypatch.setattr(config, "web_google_oauth_redirect_uri", "")
    monkeypatch.setattr(config, "web_root_user_ids", frozenset({ROOT_ID}))

    role = _role(20, "Team B")
    guild = MagicMock()
    guild.name = "Alpha"
    guild.get_role = lambda rid: role if rid == 20 else None
    cog = MagicMock()
    cog.service.gating_role_choices.return_value = [role]
    cog.service.regate_hunt = AsyncMock(return_value=["Secret Round"])
    cog.service.delete_hunt = AsyncMock(return_value=["secret-puzzle"])
    bot = MagicMock()
    bot.get_cog.side_effect = lambda name: cog if name == "Puzzles" else None
    bot.get_guild.return_value = guild
    guild.id = SNOWFLAKE
    hub = MagicMock()
    hub.id = HUB_SNOWFLAKE
    hub_role = SimpleNamespace(id=HUB_ROLE, guild=hub)
    hub.get_role = lambda rid: hub_role if rid == HUB_ROLE else None
    bot.guilds = [guild, hub]

    # Which servers OTHER_ID is an admin on; a test fills it in.
    admin_on = set()

    async def can_manage(user_id, snowflake, roles=()):
        assert roles == ADMIN_ROLES, "an organiser must not pass for an admin"
        return user_id == OTHER_ID and snowflake in admin_on

    hunt = make_hunt(id=10, uid="U1", name="Big Hunt", role_id=10, guild_id=1, archived=False,
                     roster_role_id=0)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = hunt
    pzdb = MagicMock()
    pzdb.get_all_from_hunt.return_value = []
    send = AsyncMock(return_value=True)
    rows = [{"uid": "U1", "name": "Big Hunt", "role_id": 20, "archived": 0, "roster_role_id": 0,
             "guild_snowflake": SNOWFLAKE, "puzzle_count": 7}]
    with patch("bot.web.hunt_admin.user_can_manage", can_manage), \
         patch("bot.store.HuntJsonDb", hdb), patch("bot.store.PuzzleJsonDb", pzdb), \
         patch("bot.web.data.fetch_all", AsyncMock(return_value=rows)), \
         patch("bot.web.data.get_hunt_by_uid",
               AsyncMock(return_value={"id": 10, "uid": "U1", "guild_id": 1})), \
         patch("bot.web.data.get_guilds_map",
               AsyncMock(return_value={1: {"guild_snowflake": SNOWFLAKE}})), \
         patch("bot.core.hub_channel.post", send), \
         patch("bot.web.actions._audit", AsyncMock()), \
         patch("bot.web.actions._notify_board"):
        yield SimpleNamespace(app=create_app(bot), cog=cog, hunt=hunt, hdb=hdb, send=send,
                              guild=guild, admin_on=admin_on, rows=rows)


async def _call(web, method, path, user_id=ROOT_ID, **kwargs):
    client = web.app.test_client()
    async with client.session_transaction() as sess:
        sess["user"] = {"id": user_id, "username": "russ", "global_name": "R", "avatar": None}
        sess["csrf_token"] = "t"
    resp = await getattr(client, method)(path, headers={"X-CSRF-Token": "t"}, **kwargs)
    return resp.status_code, await resp.get_json()


ROUTES = [
    ("get", "/api/admin/hunts", None),
    ("get", "/api/admin/hunts/U1/roles", None),
    ("post", "/api/admin/hunts/U1/role", {"role_id": "20"}),
    ("post", "/api/admin/hunts/U1/archive", {"archived": True}),
    ("post", "/api/admin/hunts/U1/archive-to-hub", {"confirm_name": "Big Hunt"}),
    ("delete", "/api/admin/hunts/U1", {"confirm_name": "Big Hunt"}),
]


def _nothing_changed(web):
    web.cog.service.regate_hunt.assert_not_awaited()
    web.cog.service.delete_hunt.assert_not_awaited()
    web.hdb.commit.assert_not_called()
    web.send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("admin_on", [set(), {ELSEWHERE_SNOWFLAKE}, {HUB_SNOWFLAKE}])
@pytest.mark.parametrize("method,path,body", ROUTES[1:])
async def test_a_hunt_is_not_found_by_anyone_but_its_admins(web, method, path, body, admin_on):
    """The hub case has no hub role on the hunt, so that server is not its hub."""
    web.admin_on |= admin_on
    kwargs = {"json": body} if body is not None else {}
    assert await _call(web, method, path, user_id=OTHER_ID, **kwargs) \
        == (404, {"error": "hunt_not_found"})
    _nothing_changed(web)


@pytest.mark.asyncio
@pytest.mark.parametrize("server,hub_role", [(SNOWFLAKE, 0), (HUB_SNOWFLAKE, HUB_ROLE)])
async def test_an_admin_on_the_hunts_server_or_its_hub_can_change_it(web, server, hub_role):
    web.admin_on.add(server)
    web.hunt.roster_role_id = hub_role
    status, body = await _call(web, "get", "/api/admin/hunts/U1/roles", user_id=OTHER_ID)
    assert (status, len(body["roles"])) == (200, 1)
    status, _ = await _call(web, "post", "/api/admin/hunts/U1/role", user_id=OTHER_ID,
                            json={"role_id": "20"})
    assert status == 200
    # Nobody is added to the team, whoever makes the change.
    web.cog.service.regate_hunt.assert_awaited_once_with(web.guild, web.hunt, role_id=20, actor=None)
    status, _ = await _call(web, "delete", "/api/admin/hunts/U1", user_id=OTHER_ID,
                            json={"confirm_name": "Big Hunt"})
    assert status == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id,admin_on,expected", [
    (ROOT_ID, set(), ["HERE", "TEAM", "OTHER"]),
    (OTHER_ID, set(), []),
    (OTHER_ID, {SNOWFLAKE}, ["HERE"]),
    (OTHER_ID, {HUB_SNOWFLAKE}, ["TEAM"]),
    (OTHER_ID, {SNOWFLAKE, HUB_SNOWFLAKE}, ["HERE", "TEAM"]),
])
async def test_the_list_holds_only_the_hunts_you_administer(web, user_id, admin_on, expected):
    base = web.rows[0]
    web.rows[:] = [
        {**base, "uid": "HERE"},
        {**base, "uid": "TEAM", "guild_snowflake": 423456789012345678, "roster_role_id": HUB_ROLE},
        # A team hunt whose hub role is gone: no hub can be told, so only its server's admins.
        {**base, "uid": "OTHER", "guild_snowflake": 523456789012345678, "roster_role_id": 99},
    ]
    web.admin_on |= admin_on
    status, body = await _call(web, "get", "/api/admin/hunts", user_id=user_id)
    assert (status, [h["uid"] for h in body["hunts"]]) == (200, expected)


@pytest.mark.asyncio
async def test_the_list_says_nothing_about_puzzles_but_their_number(web):
    status, body = await _call(web, "get", "/api/admin/hunts")
    assert status == 200
    assert body == {"hunts": [{
        "uid": "U1", "name": "Big Hunt", "server": "Alpha", "is_gated": True,
        "role_name": "Team B", "puzzle_count": 7, "archived": False, "is_team_hunt": False}]}


@pytest.mark.asyncio
async def test_roles_are_listed_with_string_ids_and_people_counted(web):
    _, body = await _call(web, "get", "/api/admin/hunts/U1/roles")
    assert body == {"roles": [{"id": "20", "name": "Team B", "members": 2}]}


@pytest.mark.asyncio
async def test_changing_the_role_adds_nobody_and_returns_only_a_count(web):
    status, body = await _call(web, "post", "/api/admin/hunts/U1/role", json={"role_id": "20"})
    assert (status, body) == (200, {"ok": True, "failed_count": 1, "posted": True})
    web.cog.service.regate_hunt.assert_awaited_once_with(web.guild, web.hunt, role_id=20, actor=None)
    guild, text = web.send.await_args.args
    assert guild is web.guild and "Team B" in text and "Big Hunt" in text
    assert "Secret Round" not in text


@pytest.mark.asyncio
async def test_a_refused_role_is_reported_and_nothing_is_posted(web):
    web.cog.service.regate_hunt.side_effect = RuntimeError("role_empty")
    status, body = await _call(web, "post", "/api/admin/hunts/U1/role", json={"role_id": "20"})
    assert (status, body) == (422, {"error": "role_empty"})
    web.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_archiving_marks_the_hunt_and_says_so(web):
    status, _ = await _call(web, "post", "/api/admin/hunts/U1/archive", json={"archived": True})
    assert status == 200
    assert web.hunt.archived is True
    web.hdb.commit.assert_called_once_with(web.hunt)
    assert "archived" in web.send.await_args.args[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("method, path, body", [
    ("post", "/api/admin/hunts/U1/role", {"role_id": "20"}),
    ("post", "/api/admin/hunts/U1/archive", {"archived": True}),
    ("delete", "/api/admin/hunts/U1", {"confirm_name": "Big Hunt"}),
])
async def test_every_change_may_use_a_public_bot_channel_and_reports_a_lost_note(
        web, method, path, body):
    web.send.return_value = False
    status, reply = await _call(web, method, path, json=body)
    assert (status, reply["ok"], reply["posted"]) == (200, True, False)
    assert web.send.await_args.kwargs["allow_public"] is True


@pytest.mark.asyncio
async def test_starting_a_hub_archive_keeps_its_status_and_reports_a_lost_note(web):
    from quart import jsonify

    async def started(*_args):
        return jsonify({"ok": True, "started": True}), 202

    web.send.return_value = False
    with patch("bot.web.actions.start_hub_archive", started):
        status, reply = await _call(web, "post", "/api/admin/hunts/U1/archive-to-hub",
                                    json={"confirm_name": "Big Hunt"})
    assert (status, reply) == (202, {"ok": True, "started": True, "posted": False})


@pytest.mark.asyncio
async def test_delete_needs_the_hunts_name(web):
    status, body = await _call(web, "delete", "/api/admin/hunts/U1", json={"confirm_name": "Big"})
    assert (status, body) == (400, {"error": "confirm_mismatch"})
    web.cog.service.delete_hunt.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_returns_a_count_not_names(web):
    status, body = await _call(web, "delete", "/api/admin/hunts/U1",
                               json={"confirm_name": "Big Hunt"})
    assert (status, body) == (200, {"ok": True, "failed_count": 1, "posted": True})
    web.cog.service.delete_hunt.assert_awaited_once_with(web.guild, web.hunt)
    assert "deleted" in web.send.await_args.args[1]


@pytest.mark.asyncio
async def test_the_list_query_names_only_tables_that_exist(web):
    """The database is faked here, so a mistyped table name would only fail for real."""
    from bot.store import mysqldb

    real = {cls.TABLE_NAME for cls in vars(mysqldb).values()
            if isinstance(cls, type) and isinstance(getattr(cls, "TABLE_NAME", None), str)}
    real.add("guilds")
    fetch = AsyncMock(return_value=[])
    with patch("bot.web.data.fetch_all", fetch):
        await _call(web, "get", "/api/admin/hunts")
    sql = fetch.await_args.args[0]
    named = set(re.findall(r"(?:FROM|JOIN)\s+`?(\w+)`?", sql))
    assert named - real == set()


@pytest.mark.asyncio
@pytest.mark.parametrize("code,status", [("hunt_archived", 403), ("role_is_admin", 422)])
async def test_a_refusal_reaches_the_page_and_nothing_is_posted(web, code, status):
    web.cog.service.regate_hunt.side_effect = RuntimeError(code)
    assert await _call(web, "post", "/api/admin/hunts/U1/role", json={"role_id": "20"}) \
        == (status, {"error": code})
    web.send.assert_not_awaited()
