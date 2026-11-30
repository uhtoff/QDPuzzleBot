"""L1: a button prompt never holds the puzzle lock.

!remove_answer (a take-back that reopens), the !solve cut-short prompt and
!delete_puzzle used to await the view INSIDE with_puzzle_mutex. The web
puzzle_lock never times out, so a dashboard write to that puzzle hung for the
prompt's 30 seconds. Now the command checks under the lock, prompts after the
lock is released, then takes it again and re-checks that what the user
confirmed still holds.

The puzzle is put in the command's environment so with_puzzle_mutex really
takes _PUZZLE_LOCKS[id]. Helpers are local to this file (the parallel runner
shards by file).
"""
import copy
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.answers import AnswerCountShort
from bot.core.locks import _PUZZLE_LOCKS
from bot.store.answer_data import AnswerData
from tests.conftest import make_cog, make_ctx, make_hunt, make_puzzle


def _rows(*texts):
    return [AnswerData(id=i + 1, answer=t, position=i + 1) for i, t in enumerate(texts)]


def _cog(puzzle, ctx):
    # with_puzzle_mutex reads ctx.env first; a MagicMock ctx would hand it a
    # mock puzzle (and a lock nobody else uses).
    ctx.env = None
    cog = make_cog(puzzle=None, hunt=make_hunt(channel_id=900))
    env = {"puzzle": puzzle, "tag_group": None, "hunt": None, "channel_type": "Puzzle"}
    cog.environment = {ctx.message.id: env}
    cog.get_puzzle = lambda c: env["puzzle"]
    cog.set_puzzle = lambda c, p: env.__setitem__("puzzle", p)
    cog.get_channel_type = lambda c: "Puzzle"
    cog.get_guild = lambda c: MagicMock()
    cog.get_guild_data = lambda c: MagicMock(discord_bot_emoji=":x:")
    cog.info = AsyncMock()
    cog.move_to_solved = AsyncMock()
    cog.move_to_bottom = AsyncMock()
    cog._warn_stale_sheets = AsyncMock()
    cog._present_answer_write = AsyncMock()
    cog._present_solved = AsyncMock()
    cog.service.refresh_matching_tab_safe = AsyncMock()
    cog.bot = MagicMock()
    cog.bot.get_channel.return_value = MagicMock(send=AsyncMock())
    return cog, env


class _Db:
    """PuzzleJsonDb stand-in: get_by_attr returns a copy of `row` (None: gone)."""
    def __init__(self, row):
        self.row = row

    def get_by_attr(self, **kw):
        return copy.deepcopy(self.row)


def _view(record, value, on_wait=None):
    """A ChoiceView/ConfirmView stand-in: wait() records whether the puzzle lock
    is held, runs on_wait (a concurrent change), and resolves to value."""
    class _View:
        def __init__(self, author_id, *a, **kw):
            self.value = None
            self.message = None

        async def wait(self):
            record.append(_PUZZLE_LOCKS[record.pid].locked())
            if on_wait:
                on_wait()
            self.value = value

    return _View


class _Record(list):
    def __init__(self, pid):
        super().__init__()
        self.pid = pid


def _sent(ctx):
    return [str(c.args[0]) for c in ctx.send.await_args_list if c.args]


# --- !remove_answer ----------------------------------------------------------

def _reopening(pid):
    p = make_puzzle(id=pid, solved=True, solution="APPLE/KIWI", status="solved")
    p.answers = _rows("APPLE", "KIWI")
    p.expected_answers = 2
    return p


async def _remove(pid, *, on_wait=None, db_row="same"):
    puzzle = _reopening(pid)
    ctx = make_ctx()
    cog, _env = _cog(puzzle, ctx)
    held_in_service = []

    async def remove(_g, _h, p, answer_id):
        held_in_service.append(_PUZZLE_LOCKS[pid].locked())

    cog.service.remove_answer = AsyncMock(side_effect=remove)
    db = _Db(puzzle if db_row == "same" else db_row)
    record = _Record(pid)
    with patch("bot.cogs.puzzles.PuzzleJsonDb", db), \
         patch("bot.cogs.puzzles.ConfirmView",
               _view(record, True, on_wait and (lambda: on_wait(db)))):
        await cog.remove_answer.callback(cog, ctx, ref="kiwi")
    return cog, ctx, record, held_in_service


@pytest.mark.asyncio
async def test_remove_answer_prompt_does_not_hold_the_lock():
    cog, _ctx, record, held = await _remove(9301)
    assert record == [False]                      # not held while the user chooses
    cog.service.remove_answer.assert_awaited_once()
    assert held == [True]                         # taken again for the write
    assert not _PUZZLE_LOCKS[9301].locked()


@pytest.mark.asyncio
async def test_remove_answer_refused_when_the_answers_changed_during_the_prompt():
    def change(db):
        db.row = copy.deepcopy(db.row)
        db.row.answers = _rows("APPLE")            # someone took KIWI back already
        db.row.solution = "APPLE"
        db.row.solved = False
    cog, ctx, _record, _held = await _remove(9302, on_wait=change)
    cog.service.remove_answer.assert_not_awaited()
    assert any("changed while you were confirming" in s for s in _sent(ctx)), _sent(ctx)


@pytest.mark.asyncio
async def test_remove_answer_refused_when_the_puzzle_was_deleted_during_the_prompt():
    def gone(db):
        db.row = None
    cog, ctx, _record, _held = await _remove(9303, on_wait=gone)
    cog.service.remove_answer.assert_not_awaited()
    assert any("no longer exists" in s for s in _sent(ctx)), _sent(ctx)


# --- !solve cut short ---------------------------------------------------------

def _short(pid):
    p = make_puzzle(id=pid, solved=False, solution="APPLE", status="partially solved")
    p.answers = _rows("APPLE")
    p.expected_answers = 3
    p.expected_answers_confirmed = True
    return p


async def _solve(pid, choice, *, on_wait=None):
    puzzle = _short(pid)
    ctx = make_ctx()
    cog, _env = _cog(puzzle, ctx)
    held = []

    async def solve(_g, _h, p, solution, *, solved_by=None, allow_short=False):
        if not allow_short:
            raise AnswerCountShort(2, 3)
        held.append(("solve", _PUZZLE_LOCKS[pid].locked()))
        return True

    async def add(_g, _h, p, solution, *, by=None):
        held.append(("add", _PUZZLE_LOCKS[pid].locked()))

    cog.service.solve = AsyncMock(side_effect=solve)
    cog.service.add_solution = AsyncMock(side_effect=add)
    db = _Db(puzzle)
    record = _Record(pid)
    with patch("bot.cogs.puzzles.PuzzleJsonDb", db), \
         patch("bot.cogs.puzzles.ChoiceView",
               _view(record, choice, on_wait and (lambda: on_wait(db)))):
        await cog.solve.callback(cog, ctx, solution="kiwi")
    return cog, ctx, record, held


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["solve", "add"])
async def test_solve_cut_short_prompt_does_not_hold_the_lock(choice):
    cog, _ctx, record, held = await _solve(9310, choice)
    assert record == [False]
    assert held == [(choice, True)]
    assert not _PUZZLE_LOCKS[9310].locked()


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["solve", "add"])
async def test_solve_cut_short_refused_when_the_puzzle_changed_during_the_prompt(choice):
    def solved_elsewhere(db):
        db.row = copy.deepcopy(db.row)
        db.row.solved = True
        db.row.solution = "APPLE/PEAR/PLUM"
        db.row.answers = _rows("APPLE", "PEAR", "PLUM")
    cog, ctx, _record, held = await _solve(9311, choice, on_wait=solved_elsewhere)
    assert held == []
    cog.service.add_solution.assert_not_awaited()
    assert cog.service.solve.await_count == 1          # only the first, refused one
    assert any("changed while you were choosing" in s for s in _sent(ctx)), _sent(ctx)


# --- !delete_puzzle -----------------------------------------------------------

async def _delete(pid, *, on_confirm=None):
    puzzle = make_puzzle(id=pid, name="P")
    ctx = make_ctx()
    cog, _env = _cog(puzzle, ctx)
    held = []
    db = _Db(puzzle)
    record = _Record(pid)

    async def confirm(*_a, **_kw):
        record.append(_PUZZLE_LOCKS[pid].locked())
        if on_confirm:
            on_confirm(db)
        return True

    async def delete(_g, _h, p):
        held.append(_PUZZLE_LOCKS[pid].locked())

    cog._confirm_destructive = confirm
    cog.service.delete_puzzle = AsyncMock(side_effect=delete)
    with patch("bot.cogs.puzzles.PuzzleJsonDb", db):
        await cog.delete_puzzle.callback(cog, ctx)
    return cog, ctx, record, held


@pytest.mark.asyncio
async def test_delete_puzzle_confirm_does_not_hold_the_lock():
    cog, _ctx, record, held = await _delete(9320)
    assert record == [False]
    assert held == [True]
    assert not _PUZZLE_LOCKS[9320].locked()


@pytest.mark.asyncio
async def test_delete_puzzle_refused_when_the_puzzle_was_deleted_during_the_confirm():
    def gone(db):
        db.row = None
    cog, ctx, _record, held = await _delete(9321, on_confirm=gone)
    assert held == []
    cog.service.delete_puzzle.assert_not_awaited()
    assert any("no longer exists" in s for s in _sent(ctx)), _sent(ctx)
