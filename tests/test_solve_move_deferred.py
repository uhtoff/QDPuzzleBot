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


# --- the service: solve defers and records, unsolve cancels -------------------

from unittest.mock import ANY, MagicMock  # noqa: E402

import pytest  # noqa: E402

from bot.core.errors import SheetRefreshError  # noqa: E402
from tests.conftest import make_hunt  # noqa: E402

SERVICE = "bot.core.puzzle_service"


def _service(order=None):
    """A PuzzleService over a mocked Sheets cog. *order* collects the names of
    the calls whose sequence a test reads."""
    from bot.core.puzzle_service import PuzzleService

    order = [] if order is None else order
    cog = MagicMock()
    cog.move_puzzle_to_solved_sheet = AsyncMock()
    cog.mark_solved_in_place = AsyncMock()
    cog.compute_insert_index = AsyncMock(return_value=3)
    cog.restore_puzzle_from_solved_sheet = AsyncMock(
        side_effect=lambda *a, **k: order.append("restore"))
    bot = MagicMock()
    bot.get_cog.return_value = cog
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock())
    svc.refresh_target = AsyncMock()
    svc.refresh_parent_rollup = AsyncMock()
    return svc, cog


def _patched():
    """Patch the DAOs the solve path reads; returns (patches, moves) started."""
    names = ("PuzzleJsonDb", "TagGroupJsonDb", "SheetsJsonDb", "SheetMovesDb")
    patchers = [patch(f"{SERVICE}.{n}") for n in names]
    mocks = [p.start() for p in patchers]
    puzzle_db, group_db = mocks[0], mocks[1]
    puzzle_db.get_all_from_hunt.return_value = []
    puzzle_db.get_by_attr.return_value = None
    group_db.get_by_attr.return_value = None
    group_db.get_minimeta_group.return_value = None
    return patchers, mocks[3]


@pytest.fixture
def moves():
    patchers, moves = _patched()
    try:
        yield moves
    finally:
        for p in patchers:
            p.stop()


def _solvable(**kw):
    p = make_puzzle(id=1, name="Kid", **kw)
    p.google_page_id = "111"
    p.on_solved_sheet = False
    p.additional_sheets = []
    return p


async def test_solve_in_a_tabs_hunt_with_a_solved_sheet_defers_and_records(moves):
    svc, cog = _service()
    hunt, kid = make_hunt(), _solvable()

    assert await svc.solve(None, hunt, kid, "ANSWER") is True

    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(kid, defer_move=True)
    hunt_id, pid, kind, sheet, page, due = moves.schedule.call_args.args
    assert (hunt_id, pid, kind, sheet, page) == (hunt.id, 1, "solve", "SHEET1", "111")
    assert due - kid.solve_time == datetime.timedelta(minutes=15)
    moves.schedule.assert_called_once()


async def test_no_solved_sheet_means_no_deferral(moves):
    svc, cog = _service()
    kid = _solvable()

    await svc.solve(None, make_hunt(solved_sheet_id=""), kid, "ANSWER")

    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(kid)
    moves.schedule.assert_not_called()


async def test_a_files_hunt_is_untouched(moves):
    svc, cog = _service()
    hunt, kid = make_hunt(sheet_mode="files", solved_sheet_id=""), _solvable()
    kid.google_sheet_id = "KIDFILE"

    await svc.solve(None, hunt, kid, "ANSWER")

    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(kid, hunt=hunt)
    moves.schedule.assert_not_called()


async def test_a_mini_is_untouched(moves):
    svc, cog = _service()
    mini = _solvable(mini_of=7)

    await svc.solve(None, make_hunt(), mini, "ANSWER")

    cog.mark_solved_in_place.assert_awaited_once()
    cog.move_puzzle_to_solved_sheet.assert_not_awaited()
    moves.schedule.assert_not_called()


async def test_a_tab_already_on_the_solved_spreadsheet_is_not_deferred_again(moves):
    svc, cog = _service()
    kid = _solvable(solved=True, solution="FIRST")
    kid.on_solved_sheet = True

    await svc.solve(None, make_hunt(), kid, "SECOND")

    cog.move_puzzle_to_solved_sheet.assert_awaited_once_with(kid)
    moves.schedule.assert_not_called()


async def test_a_failed_in_place_write_schedules_nothing(moves):
    svc, cog = _service()
    cog.move_puzzle_to_solved_sheet.side_effect = RuntimeError("quota")
    kid = _solvable()

    with pytest.raises(SheetRefreshError) as exc:
        await svc.solve(None, make_hunt(), kid, "ANSWER")

    assert exc.value.failed_puzzle_ids == [1]
    moves.schedule.assert_not_called()


async def test_a_failed_schedule_does_not_fail_the_solve(moves):
    svc, cog = _service()
    moves.schedule.side_effect = RuntimeError("db down")
    kid = _solvable()

    assert await svc.solve(None, make_hunt(), kid, "ANSWER") is True
    svc.refresh_target.assert_not_awaited()      # no tags; and nothing else was skipped
    svc.notifier.board_changed.assert_awaited_once()


async def test_unsolve_cancels_the_pending_move_before_restoring(moves):
    order = []
    svc, cog = _service(order)
    moves.cancel_pending.side_effect = lambda *a: order.append("cancel")
    kid = _solvable(solved=True, solution="ANSWER")

    await svc.unsolve(None, make_hunt(), kid)

    assert order == ["cancel", "restore"]
    moves.cancel_pending.assert_called_once_with(1, "solve", ANY)


async def test_unsolve_in_a_files_hunt_cancels_too(moves):
    svc, cog = _service()
    hunt, kid = make_hunt(sheet_mode="files", solved_sheet_id=""), _solvable(solved=True, solution="A")
    kid.google_sheet_id = "KIDFILE"

    await svc.unsolve(None, hunt, kid)

    moves.cancel_pending.assert_called_once_with(1, "solve", ANY)


async def test_a_failed_cancel_does_not_fail_the_unsolve(moves):
    svc, cog = _service()
    moves.cancel_pending.side_effect = RuntimeError("db down")
    kid = _solvable(solved=True, solution="ANSWER")

    await svc.unsolve(None, make_hunt(), kid)

    cog.restore_puzzle_from_solved_sheet.assert_awaited_once()


async def test_solving_again_schedules_again(moves):
    svc, cog = _service()
    hunt, kid = make_hunt(), _solvable()

    await svc.solve(None, hunt, kid, "ANSWER")
    await svc.unsolve(None, hunt, kid)
    await svc.solve(None, hunt, kid, "ANSWER")

    assert moves.schedule.call_count == 2
    assert moves.cancel_pending.call_count == 1


def test_the_delay_is_only_for_a_tab_of_the_hunt_spreadsheet_that_has_somewhere_to_go():
    """The rule itself, case by case (solve reaches it only for a non-mini)."""
    svc, _ = _service()
    tabs, files = make_hunt(), make_hunt(sheet_mode="files", solved_sheet_id="")
    assert svc._defers_solve_move(tabs, _solvable()) is True
    assert svc._defers_solve_move(make_hunt(solved_sheet_id=""), _solvable()) is False
    assert svc._defers_solve_move(files, _solvable()) is False
    assert svc._defers_solve_move(tabs, _solvable(mini_of=7)) is False
    across = _solvable()
    across.on_solved_sheet = True
    assert svc._defers_solve_move(tabs, across) is False


def test_stub_life_defaults_to_an_hour():
    with patch.object(sheet_moves.config, "stub_minutes", None, create=True):
        assert sheet_moves.stub_life() == datetime.timedelta(minutes=60)


def test_stub_life_honours_the_config_key():
    with patch.object(sheet_moves.config, "stub_minutes", 2, create=True):
        assert sheet_moves.stub_life() == datetime.timedelta(minutes=2)


def test_stub_life_ignores_anything_that_is_not_minutes():
    for bad in (True, -1, "x"):
        with patch.object(sheet_moves.config, "stub_minutes", bad, create=True):
            assert sheet_moves.stub_life() == datetime.timedelta(minutes=60)


def test_address_kinds_are_the_moves_that_leave_an_old_address():
    assert sheet_moves.ADDRESS_KINDS == ("solve", "unsolve", "move")
    assert sheet_moves.STUB == "stub"


# -- A puzzle's subpuzzles wait with it (hand-test 2026-12-25, check B7) --------

def _minis(*pairs):
    """Subpuzzles of puzzle 1 as (id, page id), in the hunt's spreadsheet."""
    out = []
    for mini_id, page in pairs:
        m = make_puzzle(id=mini_id, name=f"Mini {mini_id}", mini_of=1)
        m.google_page_id, m.google_sheet_id, m.additional_sheets = page, "", []
        out.append(m)
    return out


async def test_a_deferred_solve_takes_the_subpuzzles_tabs_to_the_end_with_it(moves):
    import bot.core.puzzle_service as ps
    svc, cog = _service()
    cog.move_tabs_to_index = AsyncMock()
    cog.spreadsheet_of = MagicMock(return_value="LIVE")
    ps.PuzzleJsonDb.get_minis.return_value = _minis((12, "222"), (11, "333"))
    plots = _solvable()
    plots.google_sheet_id = ""

    await svc.solve(None, make_hunt(), plots, "ANSWER")

    # Both, in id order, to the end (no index): after the parent's own tab.
    cog.move_tabs_to_index.assert_awaited_once_with("LIVE", ["333", "222"])


async def test_unsolving_inside_the_delay_brings_the_subpuzzles_tabs_back_after_it(moves):
    import bot.core.puzzle_service as ps
    svc, cog = _service()                       # compute_insert_index -> 3
    cog.move_tabs_to_index = AsyncMock()
    cog.spreadsheet_of = MagicMock(return_value="LIVE")
    ps.PuzzleJsonDb.get_minis.return_value = _minis((11, "333"), (12, "222"))
    plots = _solvable(solved=True, solution="ANSWER")
    plots.google_sheet_id = ""

    await svc.unsolve(None, make_hunt(), plots)

    cog.move_tabs_to_index.assert_awaited_once_with("LIVE", ["333", "222"], 4)


async def test_unsolving_after_the_crossing_leaves_the_subpuzzles_to_the_side_sync(moves):
    import bot.core.puzzle_service as ps
    svc, cog = _service()
    cog.move_tabs_to_index = AsyncMock()
    ps.PuzzleJsonDb.get_minis.return_value = _minis((11, "333"))
    plots = _solvable(solved=True, solution="ANSWER")
    plots.google_sheet_id = ""
    plots.on_solved_sheet = True

    await svc.unsolve(None, make_hunt(), plots)

    cog.move_tabs_to_index.assert_not_awaited()
