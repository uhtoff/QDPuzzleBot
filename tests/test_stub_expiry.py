"""A stub's hour is up (sheet engine stage 3): PuzzleService.apply_due_stub, the
worker dispatching to it, and reconcile leaving a standing stub alone."""
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from bot.cogs.sheet_moves import SheetMoves
from bot.core import locks, sheet_moves
from tests.conftest import make_hunt

SERVICE = "bot.core.puzzle_service"
NOW = datetime.datetime(2026, 12, 24, 15, 0)
FILE_ROW = {"id": 80, "hunt_id": 10, "puzzle_id": 1, "kind": "stub", "from_sheet_id": "OLDOWN",
            "from_page_id": "500", "from_kind": "own", "due_at": NOW, "attempts": 0}
TAB_ROW = {**FILE_ROW, "id": 81, "from_sheet_id": "HUNT", "from_page_id": "777",
           "from_kind": "hunt"}


def _http(status):
    return HttpError(SimpleNamespace(status=status, reason="x"), b"{}")


class _World:
    def __init__(self):
        from bot.core.puzzle_service import PuzzleService
        self.hunt = make_hunt(google_sheet_id="HUNT", solved_sheet_id="SOLVEDSHEET")
        self.cog = MagicMock(delete_file=AsyncMock(), delete_sheet_tab=AsyncMock())
        bot = MagicMock()
        bot.get_cog.return_value = self.cog
        self.svc = PuzzleService(bot)
        self._patchers = [patch(f"{SERVICE}.{n}") for n in
                          ("PuzzleJsonDb", "HuntJsonDb", "SheetMovesDb", "SheetFilesDb")]

    def __enter__(self):
        self.pdb, self.hdb, self.moves, self.files = [p.start() for p in self._patchers]
        self.hdb.get_by_attr.side_effect = lambda **kw: self.hunt
        self.pdb.get_by_attr.return_value = None        # no puzzle names the file
        return self

    def __exit__(self, *exc):
        for p in self._patchers:
            p.stop()

    def nothing_deleted(self):
        self.cog.delete_file.assert_not_awaited()
        self.cog.delete_sheet_tab.assert_not_awaited()


async def test_an_old_own_file_is_deleted_whole():
    with _World() as w:
        await w.svc.apply_due_stub(FILE_ROW, NOW)
        w.cog.delete_file.assert_awaited_once_with("OLDOWN")
        w.cog.delete_sheet_tab.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(80, "", "", NOW)
        w.files.sync_hunt.assert_called_once_with(10)


async def test_a_stub_in_a_shared_file_loses_only_its_tab():
    with _World() as w:
        await w.svc.apply_due_stub(TAB_ROW, NOW)
        w.cog.delete_sheet_tab.assert_awaited_once_with("777", "HUNT")
        w.cog.delete_file.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


async def test_a_file_a_puzzle_names_again_is_never_deleted():
    with _World() as w:
        w.pdb.get_by_attr.return_value = SimpleNamespace(id=1)
        await w.svc.apply_due_stub(FILE_ROW, NOW)
        w.pdb.get_by_attr.assert_called_once_with(google_sheet_id="OLDOWN")
        w.nothing_deleted()
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)
        w.moves.mark_done.assert_not_called()


@pytest.mark.parametrize("sheet", ["HUNT", "SOLVEDSHEET"])
async def test_the_hunts_own_spreadsheets_are_never_deleted_as_a_file(sheet):
    with _World() as w:
        await w.svc.apply_due_stub({**FILE_ROW, "from_sheet_id": sheet}, NOW)
        w.nothing_deleted()
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)


async def test_a_stub_tab_that_was_never_written_is_closed_without_a_call():
    with _World() as w:
        await w.svc.apply_due_stub({**TAB_ROW, "from_page_id": ""}, NOW)
        w.nothing_deleted()
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


async def test_an_own_file_whose_stub_was_never_written_is_still_deleted():
    """Its old tabs are still in it; the file going is what clears them."""
    with _World() as w:
        await w.svc.apply_due_stub({**FILE_ROW, "from_page_id": ""}, NOW)
        w.cog.delete_file.assert_awaited_once_with("OLDOWN")


async def test_the_hunt_gone_cancels_the_row():
    with _World() as w:
        w.hunt = None
        await w.svc.apply_due_stub(FILE_ROW, NOW)
        w.nothing_deleted()
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)


@pytest.mark.parametrize("status", [400, 404])
async def test_a_tab_already_gone_counts_as_done(status):
    with _World() as w:
        w.cog.delete_sheet_tab.side_effect = _http(status)
        await w.svc.apply_due_stub(TAB_ROW, NOW)
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)
        w.moves.retry_at.assert_not_called()


async def test_any_other_failure_is_tried_again_later():
    with _World() as w:
        w.cog.delete_sheet_tab.side_effect = _http(500)
        await w.svc.apply_due_stub({**TAB_ROW, "attempts": 2}, NOW)
        w.moves.retry_at.assert_called_once_with(81, NOW + sheet_moves.retry_gap(2))
        w.moves.mark_done.assert_not_called()
        w.moves.mark_cancelled.assert_not_called()


async def test_it_is_given_up_after_the_last_try():
    with _World() as w:
        w.cog.delete_file.side_effect = RuntimeError("boom")
        await w.svc.apply_due_stub({**FILE_ROW, "attempts": sheet_moves.MAX_ATTEMPTS - 1}, NOW)
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)
        w.moves.retry_at.assert_not_called()


async def test_it_never_raises():
    with _World() as w:
        w.hdb.get_by_attr.side_effect = RuntimeError("db down")
        await w.svc.apply_due_stub(FILE_ROW, NOW)


# --- the worker ----------------------------------------------------------------

async def test_the_worker_removes_a_due_stub_under_its_puzzles_lock():
    held = []
    service = MagicMock()

    async def apply(row, now):
        held.append(locks._PUZZLE_LOCKS[row["puzzle_id"]].locked())
    service.apply_due_stub = AsyncMock(side_effect=apply)
    service.apply_due_solve_move = AsyncMock()
    service.after_solve_move = AsyncMock()
    bot = MagicMock()
    bot.get_cog.side_effect = lambda name: SimpleNamespace(service=service)
    db = MagicMock()
    db.due.return_value = [FILE_ROW]
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await SheetMoves(bot).run_once(NOW) == 1
    service.apply_due_stub.assert_awaited_once_with(FILE_ROW, NOW)
    assert held == [True]
    service.apply_due_solve_move.assert_not_awaited()
    service.after_solve_move.assert_not_awaited()


# --- reconcile -----------------------------------------------------------------

def test_pending_stub_places_sorts_files_from_tabs():
    with _World() as w:
        w.moves.pending_stubs_in_hunt.return_value = [
            {"from_sheet_id": "OLDOWN", "from_page_id": "500", "from_kind": "own"},
            {"from_sheet_id": "HUNT", "from_page_id": "777", "from_kind": "hunt"},
            {"from_sheet_id": "GROUPFILE", "from_page_id": "", "from_kind": "group"},
        ]
        assert w.svc._pending_stub_places(w.hunt) == ({"OLDOWN"}, {"777"})
        w.moves.pending_stubs_in_hunt.assert_called_once_with(10)
