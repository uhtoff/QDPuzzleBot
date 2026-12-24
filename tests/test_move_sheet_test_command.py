"""!move_sheet_test: the temporary admin command that drives a tab move
(sheet engine stage 3; stage 4 replaces it with the real controls)."""
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs import puzzles as cog_module
from bot.core import locks
from tests.conftest import make_cog, make_hunt, make_puzzle

URL = "https://docs.google.com/spreadsheets/d/HUNT/edit#gid=1011"


def _setup(result, minis=(2, 3)):
    hall = make_puzzle(id=1, name="Hall")
    hunt = make_hunt()
    cog = make_cog(puzzle=hall, hunt=hunt)
    seen = {}

    async def move(h, p, to_kind):
        seen["move"] = {pid: locks._PUZZLE_LOCKS[pid].locked() for pid in (1, *minis)}
        return result

    async def after(h, p):
        seen["after"] = {pid: locks._PUZZLE_LOCKS[pid].locked() for pid in (1, *minis)}

    cog.service.move_block = AsyncMock(side_effect=move)
    cog.service.after_block_move = AsyncMock(side_effect=after)

    @asynccontextmanager
    async def relock(ctx, puzzle_id, *, with_minis=False):
        seen["with_minis"] = with_minis
        async with locks.puzzles_lock({puzzle_id, *minis}):
            yield hall
    cog._relock_puzzle = relock
    ctx = MagicMock()
    ctx.send = AsyncMock()
    return cog, ctx, hall, hunt, seen


async def _run(cog, ctx, where):
    await cog_module.Puzzles.move_sheet_test.callback(cog, ctx, where)
    return ctx.send.await_args.args[0]


async def test_it_moves_under_the_puzzles_and_its_subpuzzles_locks_then_follows_up_outside():
    cog, ctx, hall, hunt, seen = _setup({"ok": True, "moved": [1, 2, 3], "url": URL})
    said = await _run(cog, ctx, "hunt")
    cog.service.move_block.assert_awaited_once_with(hunt, hall, "hunt")
    assert seen["with_minis"] is True
    assert seen["move"] == {1: True, 2: True, 3: True}
    cog.service.after_block_move.assert_awaited_once_with(hunt, hall)
    assert seen["after"] == {1: False, 2: False, 3: False}
    assert URL in said


@pytest.mark.parametrize("reason, words", [
    ("mini", "parent"),
    ("solved", "Solved"),
    ("on_solved_sheet", "Solved"),
    ("no_sheet", "no sheet"),
    ("no_folder", "Drive folder"),
    ("already_there", "already"),
    ("sheets_error", "Nothing has changed"),
])
async def test_a_refusal_is_said_in_plain_words_and_nothing_follows(reason, words):
    cog, ctx, *_ = _setup({"ok": False, "reason": reason})
    said = await _run(cog, ctx, "own")
    assert said.startswith(":x:") and words in said
    cog.service.after_block_move.assert_not_awaited()


async def test_only_hunt_or_own_is_accepted():
    cog, ctx, *_ = _setup({"ok": True, "moved": [1], "url": URL})
    said = await _run(cog, ctx, "plum")
    assert said.startswith(":x:")
    cog.service.move_block.assert_not_awaited()


async def test_outside_a_puzzle_channel_it_does_nothing():
    cog, ctx, *_ = _setup({"ok": True, "moved": [1], "url": URL})
    cog.get_puzzle = lambda ctx: None
    said = await _run(cog, ctx, "hunt")
    assert said.startswith(":x:")
    cog.service.move_block.assert_not_awaited()


async def test_a_puzzle_deleted_while_waiting_for_the_lock_is_reported():
    cog, ctx, *_ = _setup({"ok": True, "moved": [1], "url": URL})

    @asynccontextmanager
    async def gone(ctx, puzzle_id, *, with_minis=False):
        yield None
    cog._relock_puzzle = gone
    said = await _run(cog, ctx, "hunt")
    assert said.startswith(":x:")
    cog.service.move_block.assert_not_awaited()


def test_it_is_admin_only():
    """The Admin tier, as !hunt is: one of its checks is is_admin()'s predicate."""
    mine = {c.__qualname__ for c in cog_module.Puzzles.move_sheet_test.checks}
    admin = {c.__qualname__ for c in cog_module.Puzzles.hunt.checks}
    assert mine and mine == admin
