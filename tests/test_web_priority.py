"""Setting a priority over the web: a puzzle's (PATCH) and a group's."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from quart import jsonify

from bot.core.errors import PriorityRefused
from bot.core.locks import _PUZZLE_LOCKS
from tests.conftest import make_puzzle, make_web_app, start_patches, stop_patches

GROUP, PUZZLE = "/api/tag_groups/{}/priority", "/api/puzzles/6"


@pytest.fixture
def web():
    cog = MagicMock(web_refresh_info=AsyncMock())
    locked = []

    async def set_group(hunt, group, value):
        locked.append(_PUZZLE_LOCKS[5].locked())
    cog.service.set_group_priority = AsyncMock(side_effect=set_group)
    cog.service.update_puzzle_field = AsyncMock()
    app = make_web_app("actions", cog=cog)
    groups = {7: SimpleNamespace(id=7, hunt_id=10, target_puzzle_id=5),
              8: SimpleNamespace(id=8, hunt_id=10, target_puzzle_id=0)}
    ctx = ({"hunt": {"id": 10, "uid": "U1", "archived": False}, "guild_snowflake": "123"}, None)
    hdb, gdb, pdb, audit = MagicMock(), MagicMock(), MagicMock(), AsyncMock()
    hdb.get_by_attr.return_value = SimpleNamespace(id=10, uid="U1")
    gdb.get_by_attr.side_effect = lambda **kw: groups.get(kw.get("id"))
    pdb.get_by_attr.return_value = make_puzzle(id=6)
    visible = AsyncMock(return_value=ctx)
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_tag_group", visible),
        patch("bot.web.actions._visible_hunt_for_puzzle", visible),
        patch("bot.web.actions._audit", audit),
        patch("bot.store.HuntJsonDb", hdb), patch("bot.store.TagGroupJsonDb", gdb),
        patch("bot.store.PuzzleJsonDb", pdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(client=app.test_client(), service=cog.service, groups=groups,
                              audit=audit, visible=visible, locked=locked)
    finally:
        stop_patches(patches)


async def _send(web, method, url, body):
    resp = await getattr(web.client, method)(url, json=body)
    return resp.status_code, await resp.get_json()


@pytest.mark.parametrize("gid, locked", [(7, True), (8, False)])
async def test_a_group_is_set_under_its_targets_lock(web, gid, locked):
    assert await _send(web, "post", GROUP.format(gid), {"priority": "High"}) == (200, {"ok": True})
    assert web.service.set_group_priority.await_args.args[1:] == (web.groups[gid], "High")
    assert web.locked == [locked]
    assert web.audit.await_args.kwargs["detail"] == f"tag_group_id={gid} priority=high"


@pytest.mark.parametrize("new_target", [6, 0])
async def test_a_group_whose_target_changed_while_it_waited(web, new_target):
    """It is set on the target the group has now, under that one's lock."""
    held = []

    async def set_group(hunt, group, value):
        held.append((group.target_puzzle_id, _PUZZLE_LOCKS[5].locked(), _PUZZLE_LOCKS[6].locked()))
    web.service.set_group_priority.side_effect = set_group
    async with _PUZZLE_LOCKS[5]:
        sent = asyncio.create_task(_send(web, "post", GROUP.format(7), {"priority": "high"}))
        while not _PUZZLE_LOCKS[5]._waiters:
            await asyncio.sleep(0)
        web.groups[7] = SimpleNamespace(id=7, hunt_id=10, target_puzzle_id=new_target)
    assert await sent == (200, {"ok": True})
    assert held == [(new_target, False, bool(new_target))]


async def test_a_group_deleted_while_it_waited(web):
    async with _PUZZLE_LOCKS[5]:
        sent = asyncio.create_task(_send(web, "post", GROUP.format(7), {"priority": "high"}))
        while not _PUZZLE_LOCKS[5]._waiters:
            await asyncio.sleep(0)
        del web.groups[7]
    assert await sent == (404, {"error": "round_not_found"})
    web.service.set_group_priority.assert_not_awaited()


@pytest.mark.parametrize("body", [{}, {"priority": None}, {"priority": 3}, [], "high"])
async def test_a_group_body_with_no_priority_in_it(web, body):
    assert await _send(web, "post", GROUP.format(7), body) == (400, {"error": "bad_priority"})
    web.service.set_group_priority.assert_not_awaited()


async def test_an_unknown_group(web):
    assert (await _send(web, "post", GROUP.format(9), {"priority": "high"}))[0] == 404


async def test_a_group_of_a_hunt_they_cannot_see(web):
    async def hidden(_id):
        return None, (jsonify({"error": "forbidden"}), 403)
    web.visible.side_effect = hidden
    assert (await _send(web, "post", GROUP.format(7), {"priority": "high"}))[0] == 403
    web.service.set_group_priority.assert_not_awaited()


REFUSALS = [
    (PriorityRefused("bad_priority"), 400, "Priority should be one of low, medium, high, very high, or follow."),
    (PriorityRefused("puzzle_solved"), 409, "A solved puzzle's priority is always Solved."),
    (PriorityRefused("priority_too_low", "high", ("Plum Meta",)), 409,
     "It can't be lower than High: Plum Meta is High."),
]


@pytest.mark.parametrize("refused, status, message", REFUSALS)
@pytest.mark.parametrize("method, url", [("post", GROUP.format(7)), ("patch", PUZZLE)])
async def test_a_refusal_says_why(web, method, url, refused, status, message):
    web.service.set_group_priority.side_effect = refused
    web.service.update_puzzle_field.side_effect = refused
    assert await _send(web, method, url, {"priority": "low"}) == (
        status, {"error": refused.code, "message": message})
    web.audit.assert_not_awaited()
