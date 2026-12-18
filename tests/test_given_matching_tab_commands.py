"""Task 5: !rebuild_matching in a puzzle's channel reconciles that puzzle's given
matching tab; !remove_sheet refuses the matching tab. Every puzzle here has a
second, ordinary extra sheet so refusing or flagging the wrong one fails."""
from unittest.mock import AsyncMock

from bot.cogs.puzzles import Puzzles
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_cog, make_ctx, make_hunt, make_puzzle

REFUSAL = (":x: The matching tab belongs to this puzzle's given answers "
           "and can't be removed.")


def _sheets(*, matching=True):
    plain = AdditionalSheetData()
    plain.id = 1
    plain.puzzle_name = "Scratch"
    out = [plain]
    if matching:
        m = AdditionalSheetData()
        m.id = 2
        m.puzzle_name = "Matching"
        m.given_matching = True
        out.append(m)
    return out


def _setup(*, given=("ARIEL",), matching=True, mini_of=None):
    puzzle = make_puzzle(id=1, name="Soup Test")
    puzzle.given_answers = [AnswerData(id=i + 1, answer=t, position=i + 1)
                            for i, t in enumerate(given)]
    puzzle.mini_of = mini_of
    puzzle.additional_sheets = _sheets(matching=matching)
    cog = make_cog(puzzle=puzzle, hunt=make_hunt())
    cog.service.refresh_given_matching_tab = AsyncMock(return_value=[])
    cog.service.refresh_matching_tab = AsyncMock(return_value=[])
    cog.service.remove_sheet_by_index = AsyncMock()
    cog.info = AsyncMock()
    ctx = make_ctx()
    return cog, ctx, puzzle


async def test_puzzle_branch_rewrites_given_tab_and_not_the_hunts():
    cog, ctx, puzzle = _setup()
    await Puzzles.rebuild_matching.callback(cog, ctx)
    cog.service.refresh_given_matching_tab.assert_awaited_once()
    args, kw = cog.service.refresh_given_matching_tab.await_args
    assert args[1] is puzzle and kw == {"rewrite_header_rows": True}
    cog.service.refresh_matching_tab.assert_not_awaited()
    assert ctx.send.await_args.args[0] == ":white_check_mark: Matching tab for Soup Test reconciled."


async def test_puzzle_branch_reports_problems():
    cog, ctx, _ = _setup()
    cog.service.refresh_given_matching_tab.return_value = ["a one", "b two"]
    await Puzzles.rebuild_matching.callback(cog, ctx)
    assert ctx.send.await_args.args[0] == (
        ":warning: Matching tab for Soup Test only partly reconciled: a one; b two\n"
        "If a table was deleted, delete the tab and it will be made again "
        "(notes typed on it are lost).")


async def test_puzzle_branch_reports_an_exception():
    cog, ctx, _ = _setup()
    cog.service.refresh_given_matching_tab.side_effect = RuntimeError("boom")
    await Puzzles.rebuild_matching.callback(cog, ctx)
    assert ctx.send.await_args.args[0] == (
        ":warning: Failed to reconcile the matching tab for Soup Test. "
        "Run `!rebuild_matching` again to finish.")


async def test_a_puzzle_with_only_a_matching_extra_takes_the_puzzle_branch():
    cog, ctx, _ = _setup(given=(), matching=True)
    await Puzzles.rebuild_matching.callback(cog, ctx)
    cog.service.refresh_given_matching_tab.assert_awaited_once()
    cog.service.refresh_matching_tab.assert_not_awaited()


async def test_a_mini_goes_the_old_way():
    cog, ctx, _ = _setup(mini_of=5)
    await Puzzles.rebuild_matching.callback(cog, ctx)
    cog.service.refresh_matching_tab.assert_awaited_once()
    cog.service.refresh_given_matching_tab.assert_not_awaited()


async def test_a_puzzle_with_neither_given_nor_matching_goes_the_old_way():
    cog, ctx, _ = _setup(given=(), matching=False)
    await Puzzles.rebuild_matching.callback(cog, ctx)
    cog.service.refresh_matching_tab.assert_awaited_once()
    cog.service.refresh_given_matching_tab.assert_not_awaited()


def test_rebuild_matching_holds_no_puzzle_lock():
    # with_puzzle_mutex uses functools.wraps, so a command wrapped in it carries
    # __wrapped__ (remove_sheet does; this one must not). The refresh takes its
    # own locks, so awaiting it under the puzzle's would deadlock.
    assert hasattr(Puzzles.remove_sheet.callback, "__wrapped__")
    assert not hasattr(Puzzles.rebuild_matching.callback, "__wrapped__")


async def test_remove_sheet_refuses_the_matching_tab():
    cog, ctx, _ = _setup()
    cog.service.remove_sheet_by_index.side_effect = RuntimeError("matching_sheet")
    await Puzzles.remove_sheet.callback(cog, ctx, 2)
    cog.service.remove_sheet_by_index.assert_awaited_once()
    assert cog.service.remove_sheet_by_index.await_args.args[2] == 2
    assert ctx.send.await_args.args[0] == REFUSAL
    cog.info.assert_not_awaited()


async def test_remove_sheet_still_removes_the_ordinary_one():
    cog, ctx, _ = _setup()
    await Puzzles.remove_sheet.callback(cog, ctx, 1)
    assert ctx.send.await_args.args[0] == ":white_check_mark: Removed sheet Scratch from puzzle."
