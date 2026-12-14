"""Entrypoint handling for the F2 target-puzzle delete guard.

The authoritative guard lives in service.delete_puzzle (raises ValueError);
these tests pin that both entrypoints surface it cleanly instead of as a
500 / generic failure:
  - web DELETE /api/puzzles/<id> -> 400 cannot_delete_target
  - !delete_puzzle -> a clear message, no generic ":x: Channel deletion failed"
"""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (make_hunt, make_hunt_ctx, make_puzzle, make_web_app,
                            start_patches, stop_patches)


@asynccontextmanager
async def _noop_lock(_id):
    yield


@pytest.fixture
def web():
    cog = MagicMock()
    cog.service.delete_puzzle = AsyncMock(
        side_effect=ValueError("cannot delete a target puzzle; delete its tag group")
    )
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx()
    pdb = MagicMock()
    pdb.get_by_attr.return_value = make_puzzle(id=7, is_target=True)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = make_hunt()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.store.HuntJsonDb", hdb),
    ]
    start_patches(patches)
    try:
        yield SimpleNamespace(app=app, client=app.test_client(), cog=cog)
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_web_delete_target_returns_400(web):
    resp = await web.client.delete("/api/puzzles/7")
    assert resp.status_code == 400
    assert (await resp.get_json())["error"] == "cannot_delete_target"


@pytest.mark.asyncio
async def test_bang_delete_target_sends_clear_message():
    """!delete_puzzle on a target sends a specific message, not the generic failure."""
    from bot.cogs.puzzles import Puzzles

    cog = MagicMock()
    cog.service.delete_puzzle = AsyncMock(
        side_effect=ValueError("cannot delete a target puzzle; delete its tag group")
    )
    puzzle = make_puzzle(id=7, name="Meta", is_target=True)
    cog.get_channel_type.return_value = "Puzzle"
    cog.get_puzzle.return_value = puzzle
    cog.get_hunt.return_value = make_hunt(channel_id=555)
    cog._confirm_destructive = AsyncMock(return_value=True)
    general = MagicMock()
    general.send = AsyncMock()
    cog.bot.get_channel.return_value = general

    ctx = MagicMock()
    ctx.send = AsyncMock()
    # L1: the delete runs after the confirm, under the lock taken again, on the
    # re-read puzzle; bind the real helpers onto the MagicMock cog for that.
    cog._relock_puzzle = lambda c, pid, **kw: Puzzles._relock_puzzle(cog, c, pid, **kw)
    cog._delete_puzzle_now = lambda c, p: Puzzles._delete_puzzle_now(cog, c, p)

    with patch("bot.cogs.puzzles.PuzzleJsonDb", MagicMock(**{"get_by_attr.return_value": puzzle})):
        await Puzzles.delete_puzzle.callback(cog, ctx)

    sent = " ".join(
        str(c.args[0]) for c in general.send.call_args_list + ctx.send.call_args_list if c.args
    )
    assert "target" in sent.lower()
    assert "Channel deletion failed" not in sent


@pytest.mark.asyncio
async def test_web_delete_on_an_archived_hunt_is_refused():
    """The archived 403 on this route was verified by NOTHING until now.

    Found by mutation while extracting the shared route prologue (M29): flipping
    `delete_puzzle`'s call to `allow_archived=True` left all 2105 tests green.
    Sibling routes do cover it (tests/test_delete_mini_web.py), so the gap was
    this route specifically -- and delete is the worst one to leave unpinned,
    since an archived hunt is exactly the state a stray delete should not touch.
    """
    cog = MagicMock()
    cog.service.delete_puzzle = AsyncMock()
    app = make_web_app("actions", cog=cog)

    ctx = make_hunt_ctx(archived=True)
    pdb = MagicMock()
    pdb.get_by_attr.return_value = make_puzzle(id=7)
    hdb = MagicMock()
    hdb.get_by_attr.return_value = make_hunt()

    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle", AsyncMock(return_value=(ctx, None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.store.HuntJsonDb", hdb),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().delete("/api/puzzles/7")
        assert resp.status_code == 403
        assert (await resp.get_json())["error"] == "hunt_archived"
        # The refusal must come BEFORE any deletion is attempted.
        cog.service.delete_puzzle.assert_not_awaited()
    finally:
        stop_patches(patches)


@pytest.mark.asyncio
async def test_web_delete_of_a_mini_refreshes_the_parents_pin():
    """The mini list is on the PARENT's pinned info: deleting a mini through the
    generic route must refresh that, as the nested delete_mini route does."""
    parent = make_puzzle(id=3, name="Parent")
    mini = make_puzzle(id=9, name="Kid", mini_of=3)
    cog = MagicMock()
    cog.service.delete_puzzle = AsyncMock()
    cog.web_refresh_info = AsyncMock()
    app = make_web_app("actions", cog=cog)
    pdb = MagicMock()
    pdb.get_by_attr.side_effect = lambda **kw: {9: mini, 3: parent}.get(kw["id"])
    hdb = MagicMock()
    hdb.get_by_attr.return_value = make_hunt()
    patches = [
        patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}}),
        patch("bot.web.actions._visible_hunt_for_puzzle",
              AsyncMock(return_value=(make_hunt_ctx(), None))),
        patch("bot.web.actions.require_organiser", AsyncMock(return_value=None)),
        patch("bot.web.actions._audit", AsyncMock()),
        patch("bot.web.actions.puzzle_lock", _noop_lock),
        patch("bot.store.PuzzleJsonDb", pdb),
        patch("bot.store.HuntJsonDb", hdb),
    ]
    start_patches(patches)
    try:
        resp = await app.test_client().delete("/api/puzzles/9")
    finally:
        stop_patches(patches)

    assert resp.status_code == 200
    cog.web_refresh_info.assert_awaited_once()
    assert cog.web_refresh_info.await_args.args[2] is parent


@pytest.mark.asyncio
async def test_bang_delete_puzzle_in_a_minis_thread_refreshes_the_parents_pin():
    from bot.cogs.puzzles import Puzzles

    parent = make_puzzle(id=3, name="Parent")
    mini = make_puzzle(id=9, name="Kid", mini_of=3)
    cog = MagicMock()
    cog.service.delete_puzzle = AsyncMock()
    cog.get_hunt.return_value = make_hunt(channel_id=555)
    cog.bot.get_channel.return_value = MagicMock(send=AsyncMock())
    cog.web_refresh_info = AsyncMock()
    ctx = MagicMock()
    ctx.send = AsyncMock()

    with patch("bot.cogs.puzzles.PuzzleJsonDb", MagicMock(**{"get_by_attr.return_value": parent})):
        await Puzzles._delete_puzzle_now(cog, ctx, mini)

    cog.web_refresh_info.assert_awaited_once_with(ctx.guild, cog.get_hunt.return_value, parent)


@pytest.mark.asyncio
async def test_deleting_a_puzzle_holds_its_minis_locks_too(web):
    """Its minis are deleted with it: whatever deletes a mini holds its lock."""
    from bot.core.locks import _PUZZLE_LOCKS
    held = []

    async def delete(*a):
        held.append([_PUZZLE_LOCKS[i].locked() for i in (7, 31, 32)])
    web.cog.service.delete_puzzle = AsyncMock(side_effect=delete)
    with patch("bot.store.PuzzleJsonDb.get_minis",
               MagicMock(return_value=[make_puzzle(id=31, mini_of=7)])):
        resp = await web.client.delete("/api/puzzles/7")
    assert resp.status_code == 200
    assert held == [[True, True, False]]
    assert not any(_PUZZLE_LOCKS[i].locked() for i in (7, 31))
