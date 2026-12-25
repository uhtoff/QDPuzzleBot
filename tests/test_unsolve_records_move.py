"""An unsolve that brings a tab back from the solved spreadsheet records where
the tab was, and tells open browsers (sheet engine stage 3). So does a delayed
solve move once it has happened. The lookup then sends the old address on."""
import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core.errors import SheetRefreshError
from bot.core.puzzle_service import PuzzleService
from tests.conftest import make_hunt, make_puzzle

SERVICE = "bot.core.puzzle_service"


def _world(restore):
    cog = MagicMock()
    cog.restore_puzzle_from_solved_sheet = AsyncMock(side_effect=restore)
    cog.compute_insert_index = AsyncMock(return_value=3)
    bot = MagicMock()
    bot.get_cog.return_value = cog
    svc = PuzzleService(bot)
    svc.notifier = MagicMock(board_changed=AsyncMock(), sheet_moved=AsyncMock(),
                             refresh_info=AsyncMock())
    svc.refresh_target = AsyncMock()
    svc.refresh_parent_rollup = AsyncMock()
    return svc


def _kid(on_solved):
    kid = make_puzzle(id=1, name="Kid", solved=True, solution="A")
    kid.google_sheet_id, kid.google_page_id, kid.on_solved_sheet = "", "931", on_solved
    kid.additional_sheets = []
    return kid


async def _unsolve(svc, hunt, kid):
    patchers = [patch(f"{SERVICE}.{n}") for n in
                ("PuzzleJsonDb", "TagGroupJsonDb", "SheetsJsonDb", "SheetMovesDb")]
    pdb, gdb, _, moves = [p.start() for p in patchers]
    pdb.get_all_from_hunt.return_value = []
    pdb.get_by_attr.return_value = None
    gdb.get_by_attr.return_value = None
    gdb.get_minimeta_group.return_value = None
    try:
        await svc.unsolve(None, hunt, kid)
    finally:
        for p in patchers:
            p.stop()
    return moves


async def test_a_tab_brought_back_by_an_unsolve_is_recorded_and_pushed():
    async def restore(puzzle, **kw):
        puzzle.google_page_id, puzzle.on_solved_sheet = "32", False
    svc, hunt, kid = _world(restore), make_hunt(), _kid(on_solved=True)
    moves = await _unsolve(svc, hunt, kid)
    (rec,) = moves.record_done.call_args_list
    assert rec.args[:8] == (10, 1, "unsolve", "ARCHIVE1", "931", "", "SHEET1", "32")
    assert isinstance(rec.args[8], datetime.datetime)
    svc.notifier.sheet_moved.assert_awaited_once_with(hunt, [1])


async def test_an_unsolve_inside_the_delay_moved_nothing_and_records_nothing():
    """The tab never left the hunt's spreadsheet: its link did not change."""
    async def restore(puzzle, **kw):
        pass
    svc, hunt, kid = _world(restore), make_hunt(), _kid(on_solved=False)
    moves = await _unsolve(svc, hunt, kid)
    moves.record_done.assert_not_called()
    svc.notifier.sheet_moved.assert_not_awaited()


async def test_a_restore_that_failed_records_nothing():
    async def restore(puzzle, **kw):
        raise RuntimeError("sheets 429")
    svc, hunt, kid = _world(restore), make_hunt(), _kid(on_solved=True)
    patchers = [patch(f"{SERVICE}.{n}") for n in
                ("PuzzleJsonDb", "TagGroupJsonDb", "SheetsJsonDb", "SheetMovesDb")]
    pdb, gdb, _, moves = [p.start() for p in patchers]
    pdb.get_all_from_hunt.return_value = []
    pdb.get_by_attr.return_value = None
    gdb.get_by_attr.return_value = None
    gdb.get_minimeta_group.return_value = None
    try:
        with pytest.raises(SheetRefreshError):      # the unsolve reports the failed sheet
            await svc.unsolve(None, hunt, kid)
    finally:
        for p in patchers:
            p.stop()
    moves.record_done.assert_not_called()
    svc.notifier.sheet_moved.assert_not_awaited()


async def test_a_record_that_cannot_be_written_does_not_fail_the_unsolve():
    async def restore(puzzle, **kw):
        puzzle.google_page_id, puzzle.on_solved_sheet = "32", False
    svc, hunt, kid = _world(restore), make_hunt(), _kid(on_solved=True)
    with patch(f"{SERVICE}.logger"):
        patchers = [patch(f"{SERVICE}.{n}") for n in
                    ("PuzzleJsonDb", "TagGroupJsonDb", "SheetsJsonDb", "SheetMovesDb")]
        pdb, gdb, _, moves = [p.start() for p in patchers]
        pdb.get_all_from_hunt.return_value = []
        pdb.get_by_attr.return_value = None
        gdb.get_by_attr.return_value = None
        gdb.get_minimeta_group.return_value = None
        moves.record_done.side_effect = RuntimeError("db down")
        try:
            await svc.unsolve(None, hunt, kid)
        finally:
            for p in patchers:
                p.stop()
    assert kid.solved is False


async def test_a_delayed_solve_move_tells_open_browsers():
    svc = _world(None)
    hunt, kid = make_hunt(), _kid(on_solved=True)
    with patch(f"{SERVICE}.HuntJsonDb") as hdb, patch(f"{SERVICE}.TagGroupJsonDb"), \
         patch(f"{SERVICE}.PuzzleJsonDb") as pdb:
        hdb.get_by_attr.return_value = hunt
        pdb.get_minis.return_value = []
        await svc.after_solve_move(kid)
    svc.notifier.sheet_moved.assert_awaited_once_with(hunt, [1])


async def test_the_push_goes_before_the_links_are_rewritten():
    async def restore(puzzle, **kw):
        puzzle.google_page_id, puzzle.on_solved_sheet = "32", False
    svc, hunt, kid = _world(restore), make_hunt(), _kid(on_solved=True)
    order = []
    svc.notifier.sheet_moved = AsyncMock(side_effect=lambda *a: order.append("open tabs"))
    svc._refresh_links_to_moved = AsyncMock(side_effect=lambda *a: order.append("links"))
    await _unsolve(svc, hunt, kid)
    assert order == ["open tabs", "links"]
