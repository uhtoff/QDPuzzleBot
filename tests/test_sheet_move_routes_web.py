"""Dashboard twins of !move_sheet_to, !own_file and !collect_sheets
(bot/web/actions.py; sheet engine stage 4). The routes hold no lock: the locked
runs are bot/core/sheet_ops.py, which the bang commands call too."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_hunt, make_hunt_ctx, make_puzzle, make_round, make_web_app,
                            start_patches, stop_patches)

PLUM = make_round(id=7, name="Plum", target_puzzle_id=100)
URL = "https://docs.google.com/spreadsheets/d/PLUMFILE/edit#gid=1011"


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.collect_candidates = MagicMock(
        return_value=[make_puzzle(id=1, name="Hall"), make_puzzle(id=4, name="Kid")])
    channel = MagicMock()
    channel.send = AsyncMock()
    guild = MagicMock()
    guild.get_channel.return_value = channel
    hunt = make_hunt(channel_id=555)
    app = make_web_app("actions", cog=cog, get_guild=guild)

    ctx = make_hunt_ctx()
    rdb = MagicMock()
    rdb.get_by_attr.side_effect = lambda **kw: PLUM if kw.get("id") == 7 else None
    hdb = MagicMock()
    hdb.get_by_attr.return_value = hunt
    audit = AsyncMock()
    ops = SimpleNamespace(
        move_into_group=AsyncMock(return_value={
            "ok": True, "url": URL, "moved": [1], "group": "Plum", "file_made": True}),
        own_file_again=AsyncMock(return_value={"ok": True, "url": URL, "moved": [1]}),
        collect_group=AsyncMock(return_value={
            "ok": True, "group": "Plum", "file_url": "FILEURL", "file_made": False,
            "moved": ["Hall"], "failed": [{"name": "Kid", "reason": "sheets_error"}]}))
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.TagGroupJsonDb", rdb),
        patch("bot.store.HuntJsonDb", hdb),
        patch("bot.core.sheet_ops.move_into_group", ops.move_into_group),
        patch("bot.core.sheet_ops.own_file_again", ops.own_file_again),
        patch("bot.core.sheet_ops.collect_group", ops.collect_group),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), cog=cog, audit=audit, ops=ops,
                              hunt=hunt, channel=channel)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_move_runs_the_shared_move_and_replies_with_the_new_link(web):
    resp = await web.client.post("/api/puzzles/1/sheet/move", json={"tag_group_id": 7})
    assert resp.status_code == 200
    assert await resp.get_json() == {"ok": True, "url": URL, "group": "Plum", "file_made": True}
    web.ops.move_into_group.assert_awaited_once_with(web.cog.service, web.hunt, 1, 7)
    web.audit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"tag_group_id": "x"}, {"tag_group_id": 0}])
async def test_move_without_a_group_is_refused_before_anything_runs(web, body):
    resp = await web.client.post("/api/puzzles/1/sheet/move", json=body)
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "bad_group"
    web.ops.move_into_group.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_refusal_is_a_400_with_the_slug_and_a_sentence(web):
    web.ops.move_into_group.return_value = {"ok": False, "reason": "solved"}
    resp = await web.client.post("/api/puzzles/1/sheet/move", json={"tag_group_id": 7})
    assert resp.status_code == 400
    body = await resp.get_json()
    assert body["error"] == "solved" and "solved puzzle" in body["message"]
    web.audit.assert_not_awaited()


@pytest.mark.asyncio
async def test_own_runs_the_shared_move(web):
    resp = await web.client.post("/api/puzzles/1/sheet/own")
    assert resp.status_code == 200
    assert await resp.get_json() == {"ok": True, "url": URL}
    web.ops.own_file_again.assert_awaited_once_with(web.cog.service, web.hunt, 1)

    web.ops.own_file_again.return_value = {"ok": False, "reason": "group_target"}
    resp = await web.client.post("/api/puzzles/1/sheet/own")
    assert (resp.status_code, (await resp.get_json())["error"]) == (400, "group_target")


@pytest.mark.asyncio
async def test_collect_replies_at_once_and_posts_its_summary_when_done(web):
    resp = await web.client.post("/api/tag_groups/7/collect-sheets")
    assert resp.status_code == 202
    assert await resp.get_json() == {"ok": True, "started": True, "sheets": 2, "group": "Plum"}

    from bot.web import actions
    await asyncio.gather(*list(actions._SHEET_TASKS))
    web.ops.collect_group.assert_awaited_once_with(web.cog.service, web.hunt, 7)
    said = web.channel.send.await_args.args[0]
    assert "Collected 1 sheet into **Plum**'s file: FILEURL" in said
    assert "**Kid** was not moved" in said


@pytest.mark.asyncio
async def test_a_collect_that_raises_still_says_so(web):
    web.ops.collect_group.side_effect = RuntimeError("boom")
    resp = await web.client.post("/api/tag_groups/7/collect-sheets")
    assert resp.status_code == 202
    from bot.web import actions
    await asyncio.gather(*list(actions._SHEET_TASKS))
    assert "were not collected" in web.channel.send.await_args.args[0]


@pytest.mark.asyncio
async def test_collect_for_a_group_that_has_gone_is_a_404(web):
    resp = await web.client.post("/api/tag_groups/99/collect-sheets")
    assert resp.status_code == 404
    web.ops.collect_group.assert_not_awaited()
