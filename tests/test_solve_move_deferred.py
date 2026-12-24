"""The solve delay (sheet engine stage 0; docs/superpowers/specs/
2026-12-24-sheet-engine-design.md, "The solve delay").

In a tabs hunt with a solved spreadsheet, a solve writes everything on the tab
where it is and the tab crosses to the solved spreadsheet 15 minutes later
(sheet_moves + bot/cogs/sheet_moves.py). An unsolve before then cancels the move.

Spreadsheets "LIVE" and "SOLVED". Puzzle Kid (id 1, page 111) with one extra
sheet (page 222).
"""
import datetime
from unittest.mock import AsyncMock, patch

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core import sheet_moves
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_puzzle


# --- the sheet layer ---------------------------------------------------------

def _cog(solved="SOLVED"):
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.get_spreadsheet_id = lambda: "LIVE"
    cog.get_solved_sheet_id = lambda: solved
    cog.spreadsheet_of = lambda o: "SOLVED" if (o.on_solved_sheet and solved) else "LIVE"
    cog.sheet_list = AsyncMock(return_value={"sheets": [{}, {}, {}, {}]})
    cog.get_page_name_by_id = AsyncMock(return_value="Notes")
    cog.batch_update = AsyncMock()
    return cog


def _kid():
    kid = make_puzzle(id=1, name="Kid")
    kid.google_page_id = "111"
    kid.on_solved_sheet = False
    kid.solution = "ANSWER"
    extra = AdditionalSheetData(id=222, puzzle_id=1, puzzle_name="Notes",
                                google_page_id="222", on_solved_sheet=False)
    kid.additional_sheets = [extra]
    return kid, extra


async def test_defer_move_writes_the_solve_but_moves_no_tab():
    cog = _cog()
    cog.move_puzzle_sheet = AsyncMock(side_effect=AssertionError("must not cross spreadsheets"))
    kid, extra = _kid()

    await cog.move_puzzle_to_solved_sheet(kid, defer_move=True)

    cog.batch_update.assert_awaited_once()           # the in-place batch, on the live spreadsheet
    assert cog.batch_update.await_args.kwargs == {"spreadsheet_id": "LIVE"}
    kinds = [next(iter(r)) for r in cog.batch_update.await_args.args[0]["requests"]]
    assert kinds.count("updateSheetProperties") >= 4  # both tabs: to the end, and green
    cog.move_puzzle_sheet.assert_not_awaited()
    assert (kid.google_page_id, kid.on_solved_sheet) == ("111", False)
    assert (extra.google_page_id, extra.on_solved_sheet) == ("222", False)


async def test_without_defer_move_it_still_moves_at_once():
    cog = _cog()
    cog.move_puzzle_sheet = AsyncMock(side_effect=["922", "911"])
    kid, extra = _kid()

    await cog.move_puzzle_to_solved_sheet(kid)

    assert [c.args[:2] for c in cog.move_puzzle_sheet.await_args_list] == [(True, "222"), (True, "111")]
    assert (kid.google_page_id, kid.on_solved_sheet) == ("911", True)
    assert (extra.google_page_id, extra.on_solved_sheet) == ("922", True)


# --- the delay and the retry gap ---------------------------------------------

def test_retry_gap_grows_and_is_capped():
    assert [sheet_moves.retry_gap(n).total_seconds() / 60 for n in (0, 1, 2, 11, 30)] == [5, 10, 15, 60, 60]


def test_solve_move_delay_defaults_to_15_minutes():
    with patch.object(sheet_moves.config, "solve_move_delay_minutes", None, create=True):
        assert sheet_moves.solve_move_delay() == datetime.timedelta(minutes=15)


def test_solve_move_delay_honours_the_config_key():
    with patch.object(sheet_moves.config, "solve_move_delay_minutes", 2, create=True):
        assert sheet_moves.solve_move_delay() == datetime.timedelta(minutes=2)


def test_a_nonsense_delay_falls_back_to_15_minutes():
    for bad in ("soon", -3, True):
        with patch.object(sheet_moves.config, "solve_move_delay_minutes", bad, create=True):
            assert sheet_moves.solve_move_delay() == datetime.timedelta(minutes=15)
