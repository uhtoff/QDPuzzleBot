"""A stub row is worked (sheet engine stage 3): PuzzleService.apply_due_stub, the
worker dispatching to it, and reconcile leaving a standing stub alone.

Two steps (rule agreed 2026-12-24): while the row lists old tabs, clear the old
place, without waiting for the hour; when the hour is up, remove the stub. A
file is deleted only after the first step has finished.

Hunt 10's spreadsheet "HUNT" holds 1 Reference, 11 Hall, 12 Notes, 777 (a stub).
Hall's old file "OLDOWN" holds 11 Hall, 12 Notes, 500 (a stub). Hall (id 1) now
lives at NEWFILE, tab 1011."""
import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from googleapiclient.errors import HttpError

from bot.cogs.sheet_moves import SheetMoves
from bot.core import locks, sheet_moves
from tests.conftest import make_hunt, make_puzzle

SERVICE = "bot.core.puzzle_service"
NOW = datetime.datetime(2026, 12, 24, 15, 0)
LATER = NOW + datetime.timedelta(minutes=40)
FILE_ROW = {"id": 80, "hunt_id": 10, "puzzle_id": 1, "kind": "stub", "from_sheet_id": "OLDOWN",
            "from_page_id": "500", "from_kind": "own", "due_at": NOW, "attempts": 0}
TAB_ROW = {**FILE_ROW, "id": 81, "from_sheet_id": "HUNT", "from_page_id": "777",
           "from_kind": "hunt"}
# The move did not finish: the originals are still there and no stub is, and the
# hour is not up.
UNCLEARED_TAB = {**TAB_ROW, "from_page_id": "", "old_pages": '["11", "12"]', "due_at": LATER,
                 "clear_at": NOW}
UNCLEARED_FILE = {**FILE_ROW, "from_page_id": "", "old_pages": '["11", "12"]',
                  "due_at": LATER, "clear_at": NOW}
NEW_URL = "https://docs.google.com/spreadsheets/d/NEWFILE/edit#gid=1011"


def _http(status):
    return HttpError(SimpleNamespace(status=status, reason="x"), b"{}")


def _sheets(tabs):
    return {"sheets": [{"properties": {"sheetId": sid, "title": title, "index": i}}
                       for i, (sid, title) in enumerate(tabs)]}


class _World:
    def __init__(self):
        from bot.core.puzzle_service import PuzzleService
        self.hunt = make_hunt(google_sheet_id="HUNT", solved_sheet_id="SOLVEDSHEET")
        self.hall = make_puzzle(id=1, name="Hall")
        self.hall.google_sheet_id, self.hall.google_page_id = "NEWFILE", "1011"
        self.hall.on_solved_sheet = False
        self.named = None                    # the puzzle that names the row's file again
        self.tabs_in = {
            "HUNT": [(1, "Reference"), (11, "Hall"), (12, "Notes"), (777, "Moved: Hall")],
            "OLDOWN": [(11, "Hall"), (12, "Notes"), (500, "Moved")]}
        self.cog = MagicMock(delete_file=AsyncMock(), trash_file=AsyncMock(),
                             delete_sheet_tab=AsyncMock(),
                             delete_tabs=AsyncMock(),
                             write_stub_tab=AsyncMock(return_value=900))
        self.cog.sheet_list = AsyncMock(side_effect=lambda sid: _sheets(self.tabs_in[sid]))
        self.order = MagicMock()
        self.order.attach_mock(self.cog.write_stub_tab, "write_stub_tab")
        self.order.attach_mock(self.cog.delete_tabs, "delete_tabs")
        bot = MagicMock()
        bot.get_cog.return_value = self.cog
        self.svc = PuzzleService(bot)
        self._patchers = [patch(f"{SERVICE}.{n}") for n in
                          ("PuzzleJsonDb", "HuntJsonDb", "SheetMovesDb", "SheetFilesDb")]

    def __enter__(self):
        self.pdb, self.hdb, self.moves, self.files = [p.start() for p in self._patchers]
        self.hdb.get_by_attr.side_effect = lambda **kw: self.hunt
        self.pdb.get_by_attr.side_effect = lambda **kw: (
            self.named if "google_sheet_id" in kw else self.hall if kw.get("id") == 1 else None)
        return self

    def __exit__(self, *exc):
        for p in self._patchers:
            p.stop()

    def nothing_deleted(self):
        self.cog.delete_file.assert_not_awaited()
        self.cog.trash_file.assert_not_awaited()
        self.cog.delete_sheet_tab.assert_not_awaited()
        self.cog.delete_tabs.assert_not_awaited()

    def left_pending(self):
        self.moves.mark_done.assert_not_called()
        self.moves.mark_cancelled.assert_not_called()


# --- the hour is up: the stub goes ---------------------------------------------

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


async def test_nothing_happens_before_the_hour_is_up():
    with _World() as w:
        await w.svc.apply_due_stub({**FILE_ROW, "due_at": LATER}, NOW)
        await w.svc.apply_due_stub({**TAB_ROW, "due_at": LATER}, NOW)
        w.nothing_deleted()
        w.left_pending()


async def test_a_file_a_puzzle_names_again_is_never_deleted():
    """The puzzle moved back in: only the stub tab goes, at once (the row may
    be here because move_block could not remove it), and the row is closed."""
    with _World() as w:
        w.named = SimpleNamespace(id=1)
        await w.svc.apply_due_stub({**FILE_ROW, "due_at": LATER}, NOW)
        w.pdb.get_by_attr.assert_any_call(google_sheet_id="OLDOWN")
        w.cog.delete_file.assert_not_awaited()
        w.cog.delete_sheet_tab.assert_awaited_once_with("500", "OLDOWN")
        w.moves.mark_done.assert_called_once_with(80, "", "", NOW)
        w.files.sync_hunt.assert_not_called()


@pytest.mark.parametrize("sheet", ["HUNT", "SOLVEDSHEET"])
async def test_the_hunts_own_spreadsheets_are_never_deleted_as_a_file(sheet):
    with _World() as w:
        await w.svc.apply_due_stub({**FILE_ROW, "from_sheet_id": sheet}, NOW)
        w.nothing_deleted()
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)


async def test_a_row_with_no_stub_tab_and_nothing_to_clear_is_closed_without_a_call():
    with _World() as w:
        await w.svc.apply_due_stub({**TAB_ROW, "from_page_id": ""}, NOW)
        w.nothing_deleted()
        w.cog.sheet_list.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


async def test_the_hunt_gone_cancels_the_row():
    with _World() as w:
        w.hunt = None
        await w.svc.apply_due_stub(FILE_ROW, NOW)
        w.nothing_deleted()
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)


async def test_a_stub_tab_already_gone_counts_as_done():
    with _World() as w:
        w.tabs_in["HUNT"] = [(1, "Reference")]
        await w.svc.apply_due_stub(TAB_ROW, NOW)
        w.cog.delete_sheet_tab.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


async def test_a_spreadsheet_already_gone_counts_as_done():
    with _World() as w:
        w.cog.sheet_list.side_effect = _http(404)
        await w.svc.apply_due_stub(TAB_ROW, NOW)
        w.cog.delete_sheet_tab.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


@pytest.mark.parametrize("status", [400, 500])
async def test_a_failed_delete_is_tried_again_later(status):
    """A 400 is not "already gone": Sheets also answers 400 for the only tab
    left in a spreadsheet. The stub is there (it was just read), so try again."""
    with _World() as w:
        w.cog.delete_sheet_tab.side_effect = _http(status)
        await w.svc.apply_due_stub({**TAB_ROW, "attempts": 2}, NOW)
        w.moves.retry_at.assert_called_once_with(81, NOW + sheet_moves.retry_gap(2))
        w.left_pending()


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


# --- the move did not finish: the worker clears the old place ------------------

async def test_old_tabs_left_in_a_shared_file_are_removed_without_waiting_for_the_hour():
    """A restart after the stub row was saved: the originals are live and there
    is no stub. The worker leaves the stub where the main tab was, removes the
    originals, and keeps the row for the stub's hour."""
    with _World() as w:
        await w.svc.apply_due_stub(UNCLEARED_TAB, NOW)
        w.cog.write_stub_tab.assert_awaited_once_with(
            "HUNT", "Moved: Hall", "Hall", NEW_URL, LATER, index=1)
        w.cog.delete_tabs.assert_awaited_once_with("HUNT", ["11", "12"])
        assert [c[0] for c in w.order.mock_calls] == ["write_stub_tab", "delete_tabs"]
        w.moves.set_from_page.assert_called_once_with(81, 900)
        w.moves.cleared.assert_called_once_with(81, "900")
        w.cog.delete_sheet_tab.assert_not_awaited()
        w.left_pending()


def _with_prints(row):
    return {**row, "old_pages": '[{"page": "11", "was": "a"}, {"page": "12", "was": "b"}]'}


async def test_the_worker_keeps_what_was_typed_since_and_only_once():
    """The hour of retries is as long as anyone has to type in the old tab."""
    with _World() as w:
        w.tabs_in["NEWFILE"] = [(5, "Meta"), (1011, "Hall")]
        w.cog.tab_fingerprints = AsyncMock(return_value={"11": "a", "12": "typed late"})
        w.cog.copy_tab = AsyncMock(return_value=2012)
        w.cog.delete_tabs.side_effect = RuntimeError("sheets 500")
        row = _with_prints(UNCLEARED_TAB)
        await w.svc.apply_due_stub(row, NOW)
        w.cog.copy_tab.assert_awaited_once_with(
            "12", "Notes (edited during move)", "HUNT", "NEWFILE", index=2)
        saved = [{"page": "11", "was": "a"}, {"page": "12", "was": "typed late"}]
        w.moves.set_old_pages.assert_called_once_with(81, saved)
        w.moves.retry_clear_at.assert_called_once()

        w.cog.delete_tabs.side_effect = None         # the next try, from the saved row
        await w.svc.apply_due_stub({**row, "old_pages": saved}, NOW)
        w.cog.copy_tab.assert_awaited_once()
        assert w.cog.delete_tabs.await_count == 2


@pytest.mark.parametrize("extra", [False, True])
async def test_tabs_still_in_use_are_never_cleared(extra):
    """The bot stopped after saving the clean-up and before saving the new
    addresses: the "old" tabs are still the puzzle's (or its extra sheet's)."""
    with _World() as w:
        if extra:
            sheet = MagicMock(google_sheet_id="", google_page_id="12", on_solved_sheet=False)
            w.hall.additional_sheets = [sheet]
        else:
            w.hall.google_sheet_id, w.hall.google_page_id = "", "11"
        w.pdb.get_all_from_hunt.return_value = [w.hall]
        await w.svc.apply_due_stub(_with_prints(UNCLEARED_TAB), NOW)
        w.nothing_deleted()
        w.cog.write_stub_tab.assert_not_awaited()
        w.moves.mark_cancelled.assert_called_once_with(81, NOW)


async def test_old_tabs_left_in_an_own_file_are_removed_and_the_file_is_kept_for_its_hour():
    with _World() as w:
        await w.svc.apply_due_stub(UNCLEARED_FILE, NOW)
        w.cog.write_stub_tab.assert_awaited_once_with(
            "OLDOWN", "Moved", "Hall", NEW_URL, LATER, index=0)
        w.cog.delete_tabs.assert_awaited_once_with("OLDOWN", ["11", "12"])
        w.moves.cleared.assert_called_once_with(80, "900")
        w.cog.delete_file.assert_not_awaited()
        w.left_pending()


async def test_a_stub_already_written_is_not_written_twice():
    """The stub went in, then the delete failed: only the originals still
    there are removed."""
    with _World() as w:
        w.tabs_in["HUNT"] = [(1, "Reference"), (12, "Notes"), (777, "Moved: Hall")]
        await w.svc.apply_due_stub({**UNCLEARED_TAB, "from_page_id": "777"}, NOW)
        w.cog.write_stub_tab.assert_not_awaited()
        w.cog.delete_tabs.assert_awaited_once_with("HUNT", ["12"])
        w.moves.cleared.assert_called_once_with(81, "777")


async def test_a_file_is_not_deleted_while_its_old_tabs_cannot_be_cleared():
    """The hour is up, but the old tabs are not known to be gone: people may
    still be working in them. The file stays and clearing is tried again."""
    with _World() as w:
        w.cog.write_stub_tab.side_effect = _http(500)
        await w.svc.apply_due_stub({**UNCLEARED_FILE, "due_at": NOW, "attempts": 1}, NOW)
        w.nothing_deleted()
        w.moves.retry_clear_at.assert_called_once_with(80, NOW + sheet_moves.retry_gap(1))
        w.moves.cleared.assert_not_called()
        w.left_pending()


async def test_clearing_given_up_leaves_the_file_where_it_is():
    with _World() as w:
        w.cog.delete_tabs.side_effect = _http(500)
        await w.svc.apply_due_stub(
            {**UNCLEARED_FILE, "due_at": NOW, "attempts": sheet_moves.MAX_ATTEMPTS - 1}, NOW)
        w.cog.delete_file.assert_not_awaited()
        w.moves.mark_cancelled.assert_called_once_with(80, NOW)
        w.moves.retry_clear_at.assert_not_called()


async def test_clearing_and_the_hour_together_finish_in_one_go():
    with _World() as w:
        await w.svc.apply_due_stub({**UNCLEARED_FILE, "due_at": NOW}, NOW)
        w.cog.delete_tabs.assert_awaited_once_with("OLDOWN", ["11", "12"])
        w.cog.delete_file.assert_awaited_once_with("OLDOWN")
        w.moves.mark_done.assert_called_once_with(80, "", "", NOW)


# --- the puzzle was deleted inside the hour (its row outlives it) --------------

async def test_a_deleted_puzzles_old_tabs_go_with_no_stub_left():
    with _World() as w:
        await w.svc.apply_due_stub({**UNCLEARED_TAB, "puzzle_id": None}, NOW)
        w.cog.write_stub_tab.assert_not_awaited()
        w.cog.delete_tabs.assert_awaited_once_with("HUNT", ["11", "12"])
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


async def test_a_deleted_puzzles_stub_tab_goes_at_once():
    with _World() as w:
        await w.svc.apply_due_stub({**TAB_ROW, "puzzle_id": None, "due_at": LATER}, NOW)
        w.cog.delete_sheet_tab.assert_awaited_once_with("777", "HUNT")
        w.moves.mark_done.assert_called_once_with(81, "", "", NOW)


async def test_a_deleted_puzzles_old_file_goes_at_once():
    with _World() as w:
        await w.svc.apply_due_stub({**UNCLEARED_FILE, "puzzle_id": None}, NOW)
        w.cog.delete_tabs.assert_not_awaited()       # a spreadsheet cannot be emptied
        w.cog.delete_file.assert_awaited_once_with("OLDOWN")
        w.moves.mark_done.assert_called_once_with(80, "", "", NOW)


# --- a retired group's file (review 2026-12-25) --------------------------------
#
# A group was deleted and nothing of any puzzle's is left in its file: its notes'
# rows say "retired", and the worker takes the whole file when the hour is up.
# To the BIN: the group's notes tab and tabs added by hand are in it.

RETIRED_ROW = {**FILE_ROW, "id": 82, "from_sheet_id": "OLDGROUP", "from_page_id": "600",
               "from_kind": "retired"}


async def test_a_retired_groups_file_goes_to_the_bin_not_for_good():
    with _World() as w, patch(f"{SERVICE}.drive_sharing") as sharing:
        w.tabs_in["OLDGROUP"] = [(600, "Moved: Hall"), (601, "Plum notes"), (602, "grid scratch")]
        await w.svc.apply_due_stub(RETIRED_ROW, NOW)
        w.cog.trash_file.assert_awaited_once_with("OLDGROUP")
        w.cog.delete_file.assert_not_awaited()
        w.cog.delete_sheet_tab.assert_not_awaited()
        sharing.forget_file.assert_called_once_with("OLDGROUP")
        w.moves.mark_done.assert_called_once_with(82, "", "", NOW)


async def test_a_puzzles_own_old_file_is_still_deleted_not_binned():
    """Only a group's file goes to the bin: a puzzle's old own file holds
    nothing but its note, every tab having gone with the puzzle."""
    with _World() as w:
        await w.svc.apply_due_stub(FILE_ROW, NOW)
        w.cog.delete_file.assert_awaited_once_with("OLDOWN")
        w.cog.trash_file.assert_not_awaited()


async def test_a_retired_file_waits_for_its_hour_though_the_notes_puzzle_was_deleted():
    """It holds several puzzles' notes, all waiting for the last one's hour:
    one of those puzzles being deleted does not take the others' early. (A
    deleted puzzle's OWN old file does go at once: the test above this block.)"""
    with _World() as w:
        await w.svc.apply_due_stub({**RETIRED_ROW, "puzzle_id": None, "due_at": LATER}, NOW)
        w.nothing_deleted()
        w.left_pending()


async def test_a_retired_file_a_puzzle_names_again_loses_only_the_note():
    with _World() as w:
        w.tabs_in["OLDGROUP"] = [(600, "Moved: Hall"), (601, "Plum notes")]
        w.named = SimpleNamespace(id=9)
        await w.svc.apply_due_stub(RETIRED_ROW, NOW)
        w.cog.trash_file.assert_not_awaited()
        w.cog.delete_file.assert_not_awaited()
        w.cog.delete_sheet_tab.assert_awaited_once_with("600", "OLDGROUP")


@pytest.mark.parametrize("sheet", ["HUNT", "SOLVEDSHEET"])
async def test_the_hunts_own_spreadsheets_are_never_binned_as_a_retired_file(sheet):
    with _World() as w:
        await w.svc.apply_due_stub({**RETIRED_ROW, "from_sheet_id": sheet}, NOW)
        w.nothing_deleted()
        w.moves.mark_cancelled.assert_called_once_with(82, NOW)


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
    # Read again under the lock: the row as it is now is the one worked.
    fresh = {**FILE_ROW, "from_page_id": "501", "done_at": None, "cancelled_at": None}
    db.get.return_value = fresh
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        assert await SheetMoves(bot).run_once(NOW) == 1
    db.get.assert_called_once_with(80)
    service.apply_due_stub.assert_awaited_once_with(fresh, NOW)
    assert held == [True]
    service.apply_due_solve_move.assert_not_awaited()
    service.after_solve_move.assert_not_awaited()


@pytest.mark.parametrize("fresh", [
    None,
    {**FILE_ROW, "done_at": NOW, "cancelled_at": None},
    {**FILE_ROW, "done_at": None, "cancelled_at": NOW},
])
async def test_the_worker_skips_a_stub_closed_while_it_waited_for_the_lock(fresh):
    service = MagicMock(apply_due_stub=AsyncMock())
    bot = MagicMock()
    bot.get_cog.side_effect = lambda name: SimpleNamespace(service=service)
    db = MagicMock()
    db.due.return_value = [FILE_ROW]
    db.get.return_value = fresh
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        await SheetMoves(bot).run_once(NOW)
    service.apply_due_stub.assert_not_awaited()


async def test_the_worker_cancels_a_solve_move_whose_puzzle_was_deleted():
    """Rows outlive their puzzle since migration 089 (puzzle_id NULL)."""
    service = MagicMock(apply_due_solve_move=AsyncMock())
    bot = MagicMock()
    bot.get_cog.side_effect = lambda name: SimpleNamespace(service=service)
    db = MagicMock()
    db.due.return_value = [{"id": 90, "hunt_id": 10, "puzzle_id": None, "kind": "solve"}]
    with patch("bot.cogs.sheet_moves.SheetMovesDb", db):
        await SheetMoves(bot).run_once(NOW)
    db.mark_cancelled.assert_called_once_with(90, NOW)
    service.apply_due_solve_move.assert_not_awaited()


# --- reconcile -----------------------------------------------------------------

def test_pending_stub_places_sorts_files_from_tabs():
    with _World() as w:
        w.moves.pending_stubs_in_hunt.return_value = [
            {"from_sheet_id": "OLDOWN", "from_page_id": "500", "from_kind": "own"},
            {"from_sheet_id": "HUNT", "from_page_id": "777", "from_kind": "hunt"},
            {"from_sheet_id": "GROUPFILE", "from_page_id": "", "from_kind": "group"},
            # Old tabs the worker has still to remove are expected too, not
            # orphans to adopt. In a file of its own the file covers them.
            {"from_sheet_id": "HUNT", "from_page_id": "", "from_kind": "hunt",
             "old_pages": '["11", "12"]'},
            {"from_sheet_id": "OLDOWN2", "from_page_id": "", "from_kind": "own",
             "old_pages": '["31"]'},
            # A retired group's file, waiting for its notes' hour: a whole file
            # that is expected, as an old own file is (not a stray one).
            {"from_sheet_id": "OLDGROUP", "from_page_id": "600", "from_kind": "retired"},
        ]
        assert w.svc._pending_stub_places(w.hunt) == (
            {"OLDOWN", "OLDOWN2", "OLDGROUP"}, {"777", "11", "12"})
        w.moves.pending_stubs_in_hunt.assert_called_once_with(10)
