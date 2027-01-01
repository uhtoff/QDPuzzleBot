"""GET /api/groups/<id>/chat: what a group's own page shows in the chat extension."""
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from tests.conftest import make_web_app, start_patches, stop_patches

HUNT = {"id": 4, "uid": "huntuid1", "name": "Big Hunt", "guild_id": 7, "archived": 0,
        "channel_id": 321, "google_sheet_id": "S", "solved_sheet_id": "SS", "sheet_mode": "tabs"}
TARGET = {"id": 9, "name": "Plum Meta", "url": "https://a.ex/meta", "channel_id": 444, "solved": 1,
          "mini_of": None, "hunt_id": 4, "google_sheet_id": "", "google_page_id": "12",
          "on_solved_sheet": 0}


def _group(**kw):
    return {"id": 1, "name": "Plum", "url": "https://a.ex/round/plum", "chat_channel_id": 555,
            "target_puzzle_id": 9, **kw}


@asynccontextmanager
async def _client(group, *, target=TARGET, visible=True):
    found = None if group is None else {"group": group, "hunt": HUNT}
    share = AsyncMock()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.api.data.find_group_by_id", AsyncMock(return_value=found)),
        patch("bot.web.api.data.find_puzzle_by_id", AsyncMock(
            return_value=target and {"puzzle": target, "hunt": HUNT, "file_kind": "hunt"})),
        patch("bot.web.api.data.get_guilds_map",
              AsyncMock(return_value={7: {"guild_snowflake": 777}})),
        patch("bot.web.api.resolve_membership", AsyncMock(return_value=({777}, {}))),
        patch("bot.web.api.hunt_visible", lambda *a: visible),
        patch("bot.web.api._maybe_schedule_hunt_share", share),
        patch("bot.web.api.config.web_bridge_enabled", True),
    ]
    start_patches(patches)
    try:
        c = make_web_app("api").test_client()
        c.share = share
        yield c
    finally:
        stop_patches(patches)


async def _get(c, path="/api/groups/1/chat"):
    resp = await c.get(path)
    return resp.status_code, await resp.get_json()


async def test_a_groups_own_chat():
    async with _client(_group()) as c:
        status, body = await _get(c)
        c.share.assert_awaited_once_with(1, HUNT)
    assert status == 200
    assert body == {"bridge_enabled": True, "puzzle": {
        "id": None, "name": "Plum (general)", "solved": False, "channel_id": "555",
        "discord_url": "https://discord.com/channels/777/555", "sheet_url": None,
        "page_url": "https://a.ex/round/plum", "hunt_uid": "huntuid1", "hunt_archived": False,
        "sheet_mode": None, "hunt_sheet_url": None, "group_id": 1, "group_chat": True}}


async def test_no_chat_falls_back_to_the_targets_own_reply():
    async with _client(_group(chat_channel_id=None)) as c:
        status, body = await _get(c)
        _s, target = await _get(c, "/api/puzzles/9/chat")
    assert status == 200
    assert body["puzzle"].pop("group_id") == 1
    assert body == target
    assert (body["puzzle"]["id"], body["puzzle"]["channel_id"]) == (9, "444")


async def test_no_chat_and_a_target_with_no_channel():
    async with _client(_group(chat_channel_id=0), target={**TARGET, "channel_id": None}) as c:
        status, body = await _get(c)
    assert status == 200
    p = body["puzzle"]
    assert (p["id"], p["group_id"], p["channel_id"], p["discord_url"]) == (9, 1, None, None)
    assert "group_chat" not in p


async def test_no_chat_and_no_target():
    for group, target in ((_group(chat_channel_id=None, target_puzzle_id=None, url=None), TARGET),
                          (_group(chat_channel_id=None, url=None), None)):   # a target that has gone
        async with _client(group, target=target) as c:
            status, body = await _get(c)
        p = body["puzzle"]
        assert status == 200
        assert (p["id"], p["name"], p["channel_id"], p["discord_url"], p["page_url"]) == (
            None, "Plum (general)", None, None, None)
        assert p["group_chat"] is True


async def test_hidden_and_unknown_are_the_same_404():
    for group, visible in ((_group(), False), (None, True)):
        async with _client(group, visible=visible) as c:
            assert await _get(c) == (404, {"error": "not_found_or_forbidden"})
            c.share.assert_not_awaited()
