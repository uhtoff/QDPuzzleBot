"""Moving a puzzle's tab, with its block, between spreadsheets (sheet engine
stage 3): PuzzleService.move_block and after_block_move.

Hunt 10 is a files hunt: its own spreadsheet "HUNT", Drive folder "FOLDER".
Hall (id 1) has an extra sheet and two subpuzzles, Left (2) and Right (3).
In its own file "OWN" the tabs are, in order:
    11 Hall, 12 Notes (extra), 21 Left, 31 Right, 99 Scratch (nobody's).
Copies get page ids 1011, 1012, ... (the old id + 1000).
"""
import datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from bot.core import sheet_moves
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle

SERVICE = "bot.core.puzzle_service"
NOW = datetime.datetime(2026, 12, 24, 14, 0, tzinfo=datetime.timezone.utc)
HOUR = datetime.timedelta(minutes=60)
OWN_TABS = [(11, "Hall"), (12, "Notes"), (21, "Left"), (31, "Right"), (99, "Scratch")]


def _sheets(tabs):
    return {"sheets": [{"properties": {"sheetId": sid, "title": title, "index": i}}
                       for i, (sid, title) in enumerate(tabs)]}


def _entries(*pages):
    """What the stub row stores for tabs nobody has edited."""
    return [{"page": p, "was": f"was {p}"} for p in pages]


def _block(in_file="OWN"):
    hall = make_puzzle(id=1, name="Hall")
    hall.google_sheet_id, hall.google_page_id, hall.on_solved_sheet = in_file, "11", False
    notes = AdditionalSheetData(id=5, puzzle_id=1, puzzle_name="Notes",
                                google_page_id="12", google_sheet_id=in_file)
    hall.additional_sheets = [notes]
    minis = []
    for pid, name, page in ((2, "Left", "21"), (3, "Right", "31")):
        mini = make_puzzle(id=pid, name=name, mini_of=1)
        mini.google_sheet_id, mini.google_page_id, mini.on_solved_sheet = in_file, page, False
        mini.additional_sheets = []
        minis.append(mini)
    return hall, notes, minis


class _World:
    def __init__(self, in_file="OWN", source_tabs=OWN_TABS, hunt=None):
        from bot.core.puzzle_service import PuzzleService

        self.hunt = hunt or make_hunt(google_sheet_id="HUNT", solved_sheet_id="",
                                      sheet_mode="files", drive_folder_id="FOLDER")
        self.hall, self.notes, self.minis = _block(in_file)
        self.order = MagicMock()          # one mock, so call order across parts is visible
        self.cog = MagicMock()
        # What each spreadsheet holds; one not listed here holds the source's tabs.
        self.tabs_in: dict = {}
        self.cog.sheet_list = AsyncMock(
            side_effect=lambda sid: _sheets(self.tabs_in.get(sid, source_tabs)))
        self.cog.copy_tab = AsyncMock(side_effect=lambda page, *a, **kw: int(page) + 1000)
        self.cog.new_empty_file = AsyncMock(return_value=("NEWFILE", [{"sheetId": 1}]))
        self.cog.finish_empty_file = AsyncMock()
        self.cog.write_stub_tab = AsyncMock(return_value=500)
        self.typed: dict = {}             # tab id -> what is in it, if not its id
        self.cog.tab_fingerprints = AsyncMock(
            side_effect=lambda sid, pages: {str(p): self.typed.get(str(p), f"was {p}")
                                            for p in pages})
        self.cog.delete_tabs = AsyncMock()
        self.cog.delete_sheet_tab = AsyncMock()
        self.cog.delete_file = AsyncMock()
        self.order.attach_mock(self.cog.delete_tabs, "delete_tabs")
        self.order.attach_mock(self.cog.write_stub_tab, "write_stub_tab")
        bot = MagicMock()
        bot.get_cog.return_value = self.cog
        self.svc = PuzzleService(bot)
        self.svc.notifier = MagicMock(board_changed=AsyncMock(), refresh_info=AsyncMock(),
                                      sheet_moved=AsyncMock())
        self._patchers = [patch(f"{SERVICE}.{n}") for n in
                          ("PuzzleJsonDb", "SheetsJsonDb", "SheetMovesDb", "SheetFilesDb",
                           "TagGroupJsonDb")]

    def __enter__(self):
        self.pdb, self.sdb, self.moves, self.files, self.gdb = [
            p.start() for p in self._patchers]
        self.pdb.get_minis.return_value = self.minis
        # Hall by id, and whichever file it is in now by spreadsheet.
        self.pdb.get_by_attr.side_effect = lambda **kw: (
            self.hall if kw.get("id") == 1 or (
                "google_sheet_id" in kw and kw["google_sheet_id"] == self.hall.google_sheet_id)
            else None)
        self.files.kind_of.side_effect = lambda hunt_id, sid: "own" if sid == "OWN" else None
        self.moves.pending_stubs.return_value = []
        self.moves.schedule.return_value = 70
        self.order.attach_mock(self.moves.schedule, "schedule")
        self.order.attach_mock(self.pdb.commit, "commit")
        return self

    def __exit__(self, *exc):
        for p in self._patchers:
            p.stop()

    def untouched(self):
        self.cog.copy_tab.assert_not_awaited()
        self.cog.new_empty_file.assert_not_awaited()
        self.pdb.commit.assert_not_called()
        self.moves.record_done.assert_not_called()
        self.moves.schedule.assert_not_called()

    async def to_hunt(self):
        return await self.svc.move_block(self.hunt, self.hall, "hunt", now=NOW)

    async def to_own(self):
        return await self.svc.move_block(self.hunt, self.hall, "own", now=NOW)


# --- refusals: no Sheets call, nothing saved -----------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("change, to_kind, reason", [
    (lambda w: setattr(w.hall, "mini_of", 9), "hunt", "mini"),
    (lambda w: setattr(w.hall, "solved", True), "hunt", "solved"),
    (lambda w: setattr(w.hall, "on_solved_sheet", True), "hunt", "on_solved_sheet"),
    (lambda w: setattr(w.hall, "google_page_id", ""), "hunt", "no_sheet"),
    (lambda w: None, "own", "already_there"),
    (lambda w: setattr(w.hall, "google_sheet_id", ""), "hunt", "already_there"),
])
async def test_refusals_touch_nothing(change, to_kind, reason):
    with _World() as w:
        change(w)
        result = await w.svc.move_block(w.hunt, w.hall, to_kind, now=NOW)
        assert result == {"ok": False, "reason": reason}
        w.untouched()


@pytest.mark.asyncio
async def test_to_own_is_refused_in_a_hunt_with_no_folder():
    hunt = make_hunt(google_sheet_id="HUNT", solved_sheet_id="", drive_folder_id="")
    with _World(in_file="", source_tabs=[(11, "Hall")], hunt=hunt) as w:
        assert await w.to_own() == {"ok": False, "reason": "no_folder"}
        w.untouched()


# --- own file -> the hunt's spreadsheet ----------------------------------------

@pytest.mark.asyncio
async def test_own_to_hunt_repoints_puzzle_minis_and_extras():
    with _World() as w:
        result = await w.to_hunt()
        assert result == {"ok": True, "moved": [1, 2, 3],
                          "url": "https://docs.google.com/spreadsheets/d/HUNT/edit#gid=1011"}
        assert (w.hall.google_sheet_id, w.hall.google_page_id) == ("", "1011")
        assert (w.notes.google_sheet_id, w.notes.google_page_id) == ("", "1012")
        assert [(m.google_sheet_id, m.google_page_id) for m in w.minis] == [
            ("", "1021"), ("", "1031")]
        assert w.pdb.commit.call_args_list == [call(w.hall), call(w.minis[0]), call(w.minis[1])]
        w.sdb.commit.assert_called_once_with(w.notes)
        w.files.sync_hunt.assert_called_once_with(10)


@pytest.mark.asyncio
async def test_move_block_copies_main_tab_first_and_names_each_as_it_was():
    with _World() as w:
        await w.to_hunt()
        assert w.cog.copy_tab.await_args_list == [
            call("11", "Hall", "OWN", "HUNT", index=None),
            call("12", "Notes", "OWN", "HUNT", index=None),
            call("21", "Left", "OWN", "HUNT", index=None),
            call("31", "Right", "OWN", "HUNT", index=None),
            call("99", "Scratch", "OWN", "HUNT", index=None),
        ]


@pytest.mark.asyncio
async def test_leaving_an_own_file_takes_tabs_nobody_recorded():
    with _World() as w:
        await w.to_hunt()
        assert "99" in [c.args[0] for c in w.cog.copy_tab.await_args_list]


@pytest.mark.asyncio
async def test_the_old_own_file_is_left_as_one_stub_tab():
    with _World() as w:
        await w.to_hunt()
        w.cog.write_stub_tab.assert_awaited_once_with(
            "OWN", "Moved", "Hall",
            "https://docs.google.com/spreadsheets/d/HUNT/edit#gid=1011", NOW + HOUR, index=0)
        w.cog.delete_tabs.assert_awaited_once_with("OWN", ["11", "12", "21", "31", "99"])
        w.cog.delete_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_one_move_row_per_puzzle_in_the_block_and_one_stub():
    with _World() as w:
        await w.to_hunt()
        assert w.moves.record_done.call_args_list == [
            call(10, 1, "move", "OWN", "11", "own", "HUNT", "1011", NOW),
            call(10, 2, "move", "OWN", "21", "own", "HUNT", "1021", NOW),
            call(10, 3, "move", "OWN", "31", "own", "HUNT", "1031", NOW),
        ]
        # The stub row lists the originals, due to go at once ...
        w.moves.schedule.assert_called_once_with(
            10, 1, "stub", "OWN", "", NOW + HOUR, from_kind="own", replace=False,
            old_pages=_entries("11", "12", "21", "31", "99"), clear_at=NOW)
        # ... and is told they have gone, so only the stub is left to remove.
        w.moves.set_from_page.assert_called_once_with(70, 500)
        w.moves.cleared.assert_called_once_with(70, "500")


@pytest.mark.asyncio
async def test_move_block_records_the_stub_then_saves_before_removing_originals():
    """A restart between any two steps must leave the database naming tabs that
    exist, and the worker knowing there is an old place to clear: so the stub
    row comes first (review 2026-12-27, finding 3)."""
    with _World() as w:
        await w.to_hunt()
        names = [c[0] for c in w.order.mock_calls]
        assert names.index("schedule") < names.index("commit") < names.index("delete_tabs")
        assert names.index("write_stub_tab") < names.index("delete_tabs")


@pytest.mark.asyncio
async def test_the_stub_life_follows_the_config():
    with _World() as w, patch.object(sheet_moves.config, "stub_minutes", 3, create=True):
        await w.to_hunt()
        assert w.moves.schedule.call_args.args[5] == NOW + datetime.timedelta(minutes=3)


# --- the hunt's spreadsheet -> a file of its own -------------------------------

HUNT_TABS = [(1, "Reference"), (11, "Hall"), (12, "Notes"), (21, "Left"), (31, "Right"),
             (40, "Other puzzle")]


@pytest.mark.asyncio
async def test_hunt_to_own_makes_a_file_fills_it_in_order_and_trims_it():
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        result = await w.to_own()
        assert result["ok"] is True
        assert result["url"] == "https://docs.google.com/spreadsheets/d/NEWFILE/edit#gid=1011"
        w.cog.new_empty_file.assert_awaited_once_with("Hall", "FOLDER")
        assert w.cog.copy_tab.await_args_list == [
            call("11", "Hall", "HUNT", "NEWFILE", index=0),
            call("12", "Notes", "HUNT", "NEWFILE", index=1),
            call("21", "Left", "HUNT", "NEWFILE", index=2),
            call("31", "Right", "HUNT", "NEWFILE", index=3),
        ]
        w.cog.finish_empty_file.assert_awaited_once_with("NEWFILE", [{"sheetId": 1}])
        assert [(o.google_sheet_id, o.google_page_id)
                for o in (w.hall, w.notes, *w.minis)] == [
            ("NEWFILE", "1011"), ("NEWFILE", "1012"), ("NEWFILE", "1021"), ("NEWFILE", "1031")]


@pytest.mark.asyncio
async def test_leaving_a_shared_file_takes_only_the_block_and_leaves_a_stub_tab_there():
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        await w.to_own()
        w.cog.write_stub_tab.assert_awaited_once_with(
            "HUNT", "Moved: Hall", "Hall",
            "https://docs.google.com/spreadsheets/d/NEWFILE/edit#gid=1011", NOW + HOUR, index=1)
        w.cog.delete_tabs.assert_awaited_once_with("HUNT", ["11", "12", "21", "31"])
        assert w.moves.record_done.call_args_list[0] == call(
            10, 1, "move", "HUNT", "11", "hunt", "NEWFILE", "1011", NOW)
        w.moves.schedule.assert_called_once_with(
            10, 1, "stub", "HUNT", "", NOW + HOUR, from_kind="hunt", replace=False,
            old_pages=_entries("11", "12", "21", "31"), clear_at=NOW)


# --- failure -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_move_block_failure_leaves_everything_as_it_was():
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.cog.copy_tab.side_effect = [1011, 1012, RuntimeError("sheets 500")]
        assert await w.to_own() == {"ok": False, "reason": "sheets_error"}
        # The new file goes, and its two copies with it.
        w.cog.delete_file.assert_awaited_once_with("NEWFILE")
        assert (w.hall.google_sheet_id, w.hall.google_page_id) == ("", "11")
        assert w.notes.google_page_id == "12"
        w.pdb.commit.assert_not_called()
        w.sdb.commit.assert_not_called()
        w.moves.record_done.assert_not_called()
        w.moves.schedule.assert_not_called()
        w.cog.write_stub_tab.assert_not_awaited()
        w.cog.delete_tabs.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_copy_into_a_shared_file_removes_the_copies_already_made():
    with _World() as w:
        w.cog.copy_tab.side_effect = [1011, 1012, RuntimeError("sheets 500")]
        assert await w.to_hunt() == {"ok": False, "reason": "sheets_error"}
        assert w.cog.delete_sheet_tab.await_args_list == [call(1011, "HUNT"), call(1012, "HUNT")]
        w.cog.delete_file.assert_not_awaited()
        w.pdb.commit.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("in_file, tabs, move", [("", HUNT_TABS, "to_own"),
                                                 ("OWN", OWN_TABS, "to_hunt")])
async def test_a_stub_that_cannot_be_written_leaves_the_old_tabs_for_the_worker(
        in_file, tabs, move):
    """The move has happened. The stub goes in before the originals come out,
    so with no stub they stay, and the row still lists them: the worker clears
    the old place on its next tick (rule agreed 2026-12-24)."""
    with _World(in_file=in_file, source_tabs=tabs) as w:
        w.cog.write_stub_tab.side_effect = RuntimeError("sheets 500")
        result = await getattr(w, move)()
        assert result["ok"] is True
        w.cog.delete_tabs.assert_not_awaited()
        assert w.moves.schedule.call_args.kwargs["clear_at"] == NOW
        w.moves.set_from_page.assert_not_called()
        w.moves.cleared.assert_not_called()


@pytest.mark.asyncio
async def test_originals_that_cannot_be_deleted_are_left_for_the_worker():
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.cog.delete_tabs.side_effect = RuntimeError("sheets 500")
        result = await w.to_own()
        assert result["ok"] is True
        assert w.moves.schedule.call_args.kwargs["old_pages"] == _entries("11", "12", "21", "31")
        # The stub's tab is saved, so the worker does not write a second one.
        w.moves.set_from_page.assert_called_once_with(70, 500)
        w.moves.cleared.assert_not_called()


@pytest.mark.asyncio
async def test_a_tab_that_is_not_in_the_source_keeps_its_address():
    """Right's tab (31) and the extra sheet (12) are missing from the file:
    neither is copied, so neither may be pointed at the new spreadsheet."""
    with _World(source_tabs=[(11, "Hall"), (21, "Left")]) as w:
        result = await w.to_hunt()
        assert result["ok"] is True
        assert (w.hall.google_sheet_id, w.hall.google_page_id) == ("", "1011")
        assert (w.minis[0].google_sheet_id, w.minis[0].google_page_id) == ("", "1021")
        assert (w.minis[1].google_sheet_id, w.minis[1].google_page_id) == ("OWN", "31")
        assert (w.notes.google_sheet_id, w.notes.google_page_id) == ("OWN", "12")
        assert w.pdb.commit.call_args_list == [call(w.hall), call(w.minis[0])]
        w.sdb.commit.assert_not_called()
        assert [c.args[1] for c in w.moves.record_done.call_args_list] == [1, 2]


@pytest.mark.asyncio
async def test_a_save_that_fails_puts_the_old_ids_back_and_removes_the_copies():
    with _World() as w:
        seen = []

        def commit(puzzle):
            seen.append((puzzle.id, puzzle.google_sheet_id, puzzle.google_page_id))
            if len(seen) == 2:
                raise RuntimeError("db down")
        w.pdb.commit.side_effect = commit
        assert await w.to_hunt() == {"ok": False, "reason": "not_saved"}
        # Hall was saved with its new tab, Left failed, Hall was saved again as it was.
        assert seen == [(1, "", "1011"), (2, "", "1021"), (1, "OWN", "11")]
        assert [(o.google_sheet_id, o.google_page_id)
                for o in (w.hall, w.notes, *w.minis)] == [
            ("OWN", "11"), ("OWN", "12"), ("OWN", "21"), ("OWN", "31")]
        assert w.cog.delete_sheet_tab.await_args_list == [
            call(n, "HUNT") for n in (1011, 1012, 1021, 1031, 1099)]
        w.moves.record_done.assert_not_called()
        # The clean-up saved for the move must not run: its tabs are in use.
        w.moves.mark_cancelled.assert_called_once_with(70, NOW)
        w.cog.write_stub_tab.assert_not_awaited()
        w.cog.delete_tabs.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("in_file, tabs, move, undone", [
    ("OWN", OWN_TABS, "to_hunt", 5), ("", HUNT_TABS, "to_own", 0)])
async def test_a_clean_up_that_cannot_be_saved_refuses_the_move(in_file, tabs, move, undone):
    with _World(in_file=in_file, source_tabs=tabs) as w:
        w.moves.schedule.side_effect = RuntimeError("db down")
        assert await getattr(w, move)() == {"ok": False, "reason": "not_saved"}
        assert (w.hall.google_sheet_id, w.hall.google_page_id) == (in_file, "11")
        w.pdb.commit.assert_not_called()
        w.moves.record_done.assert_not_called()
        w.cog.delete_tabs.assert_not_awaited()
        assert w.cog.delete_sheet_tab.await_count == undone       # the copies
        assert w.cog.delete_file.await_count == (0 if undone else 1)


@pytest.mark.asyncio
async def test_an_old_address_that_cannot_be_recorded_does_not_stop_the_clean_up():
    with _World() as w:
        w.moves.record_done.side_effect = RuntimeError("db down")
        assert (await w.to_hunt())["ok"] is True
        w.cog.delete_tabs.assert_awaited_once()
        w.moves.cleared.assert_called_once_with(70, "500")


# --- typed in while it moved (review 2026-12-27, finding 2) --------------------

@pytest.mark.asyncio
async def test_a_tab_edited_during_the_move_is_copied_again_before_it_goes():
    with _World() as w:
        w.tabs_in["HUNT"] = [(1, "Reference"), (1011, "Hall"), (1012, "Notes")]

        def copy(page, *_args, **_kw):
            if page == "31":                       # the last of the block's copies but one
                w.typed["11"] = "an answer typed late"
            return int(page) + 1000
        w.cog.copy_tab.side_effect = copy
        w.order.attach_mock(w.cog.copy_tab, "copy_tab")
        assert (await w.to_hunt())["ok"] is True

        assert w.cog.copy_tab.await_args_list[5:] == [
            call("11", "Hall (edited during move)", "OWN", "HUNT", index=2)]
        assert w.order.mock_calls[-1] == call.delete_tabs("OWN", ["11", "12", "21", "31", "99"])
        # The puzzle keeps the copy it was given; the late one sits beside it.
        assert w.hall.google_page_id == "1011"


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["check", "copy"])
async def test_old_tabs_stay_when_late_edits_cannot_be_kept(broken):
    with _World() as w:
        first = {str(p): f"was {p}" for p, _ in OWN_TABS}
        if broken == "check":
            w.cog.tab_fingerprints.side_effect = [first, RuntimeError("sheets 500")]
        else:
            w.cog.tab_fingerprints.side_effect = [first, {**first, "11": "edited"}]
            w.cog.copy_tab.side_effect = [1011, 1012, 1021, 1031, 1099, RuntimeError("500")]
        assert (await w.to_hunt())["ok"] is True
        w.cog.delete_tabs.assert_not_awaited()
        w.moves.cleared.assert_not_called()          # the worker tries again


@pytest.mark.asyncio
async def test_copies_stay_when_the_old_ids_could_not_be_put_back():
    """The database must never name a tab that is gone."""
    with _World() as w:
        w.pdb.commit.side_effect = [None, RuntimeError("db down"), RuntimeError("db down")]
        assert await w.to_hunt() == {"ok": False, "reason": "not_saved"}
        w.cog.delete_sheet_tab.assert_not_awaited()


@pytest.mark.asyncio
async def test_one_copy_that_will_not_go_does_not_keep_the_rest():
    with _World() as w:
        w.cog.copy_tab.side_effect = [1011, 1012, RuntimeError("sheets 500")]
        w.cog.delete_sheet_tab.side_effect = [RuntimeError("sheets 500"), None]
        assert await w.to_hunt() == {"ok": False, "reason": "sheets_error"}
        assert w.cog.delete_sheet_tab.await_args_list == [call(1011, "HUNT"), call(1012, "HUNT")]


# --- undo: moving back inside the hour -----------------------------------------

@pytest.mark.asyncio
async def test_undo_to_own_reuses_the_stub_file():
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        # What the old file holds when its stub comes to be removed: the stub
        # and the tabs just copied back in. (Stage 4: a note that is a file's
        # ONLY tab is left there, so the fake has to show the copies, as Sheets
        # would. The assertions below are unchanged.)
        w.tabs_in["OLDOWN"] = [(500, "Moved"), (1011, "Hall")]
        w.moves.pending_stubs.return_value = [
            {"id": 60, "puzzle_id": 1, "from_sheet_id": "OLDOWN", "from_page_id": "500",
             "from_kind": "own"}]
        result = await w.to_own()
        assert result["url"] == "https://docs.google.com/spreadsheets/d/OLDOWN/edit#gid=1011"
        w.cog.new_empty_file.assert_not_awaited()
        w.cog.finish_empty_file.assert_not_awaited()
        assert w.cog.copy_tab.await_args_list[0] == call("11", "Hall", "HUNT", "OLDOWN", index=0)
        # Its stub tab goes, and the file, in use again, is never deleted.
        w.cog.delete_sheet_tab.assert_awaited_once_with("500", "OLDOWN")
        w.cog.delete_file.assert_not_awaited()
        w.moves.mark_done.assert_called_once_with(60, "", "", NOW)
        assert w.hall.google_sheet_id == "OLDOWN"


@pytest.mark.asyncio
@pytest.mark.parametrize("stub", [
    {"from_page_id": ""},                               # its stub was never written
    {"from_page_id": "500", "old_pages": '["11"]'},     # its old tabs are still in it
])
async def test_an_old_own_file_that_is_not_clear_yet_is_not_reused(stub):
    """It still holds the old tabs: copying into it would double them."""
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.moves.pending_stubs.return_value = [
            {"id": 60, "puzzle_id": 1, "from_sheet_id": "OLDOWN", "from_kind": "own", **stub}]
        await w.to_own()
        w.cog.new_empty_file.assert_awaited_once()
        w.moves.bring_forward.assert_not_called()
        w.moves.mark_done.assert_not_called()
        w.moves.mark_cancelled.assert_not_called()


@pytest.mark.asyncio
async def test_a_retired_groups_file_is_never_reused_as_a_puzzles_own():
    """The puzzle's note stands in a deleted group's file, which is on its way
    to the bin with other puzzles' notes and the group's own tabs in it
    (review 2026-12-25). "A file of its own" is a new file, not that one."""
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.moves.pending_stubs.return_value = [
            {"id": 60, "puzzle_id": 1, "from_sheet_id": "OLDGROUP", "from_page_id": "500",
             "from_kind": "retired"}]
        await w.to_own()
        w.cog.new_empty_file.assert_awaited_once()
        assert w.hall.google_sheet_id != "OLDGROUP"
        w.moves.bring_forward.assert_not_called()


def _stubs_in_hunt_and_elsewhere(w):
    w.tabs_in["HUNT"] = [(1, "Reference"), (777, "Moved: Hall")]
    w.moves.pending_stubs.return_value = [
        {"id": 61, "puzzle_id": 1, "from_sheet_id": "HUNT", "from_page_id": "777",
         "from_kind": "hunt"},
        {"id": 62, "puzzle_id": 1, "from_sheet_id": "ELSEWHERE", "from_page_id": "888",
         "from_kind": "group"}]


@pytest.mark.asyncio
async def test_moving_back_into_a_shared_file_removes_its_stub_tab():
    with _World() as w:
        _stubs_in_hunt_and_elsewhere(w)
        await w.to_hunt()
        w.cog.delete_sheet_tab.assert_awaited_once_with("777", "HUNT")
        w.moves.mark_done.assert_called_once_with(61, "", "", NOW)


@pytest.mark.asyncio
async def test_a_stub_that_will_not_go_on_the_way_back_is_left_due_for_the_worker():
    """It is made due BEFORE the try, so a failure (or a restart) cannot leave
    it standing for the rest of its hour, or pending against a file in use."""
    with _World() as w:
        _stubs_in_hunt_and_elsewhere(w)
        w.cog.delete_sheet_tab.side_effect = RuntimeError("sheets 500")
        result = await w.to_hunt()
        assert result["ok"] is True
        w.moves.bring_forward.assert_called_once_with(61, NOW)
        w.moves.retry_at.assert_called_once_with(61, NOW + sheet_moves.retry_gap(0))
        w.moves.mark_done.assert_not_called()
        w.moves.mark_cancelled.assert_not_called()


# --- after the move ------------------------------------------------------------

@pytest.mark.asyncio
async def test_after_block_move_pushes_sheet_moved_with_every_puzzle_id():
    with _World() as w:
        w.gdb.get_by_attr.return_value = None
        await w.svc.after_block_move(w.hunt, w.hall)
        w.svc.notifier.sheet_moved.assert_awaited_once_with(w.hunt, [1, 2, 3])
        w.svc.notifier.board_changed.assert_awaited_once_with(w.hunt)


@pytest.mark.asyncio
async def test_after_block_move_refreshes_the_roll_ups_that_link_to_the_tabs():
    with _World() as w:
        w.hall.tags, w.minis[0].tags = [7], [8]
        groups = {7: MagicMock(id=7), 8: MagicMock(id=8)}
        w.gdb.get_by_attr.side_effect = lambda **kw: groups.get(kw.get("id"))
        with patch.object(w.svc, "refresh_target", new=AsyncMock()) as target, \
             patch.object(w.svc, "refresh_parent_rollup", new=AsyncMock()) as parent:
            await w.svc.after_block_move(w.hunt, w.hall)
        assert target.await_args_list == [call(w.hunt, groups[7]), call(w.hunt, groups[8])]
        parent.assert_awaited_once_with(w.hunt, w.hall)


@pytest.mark.asyncio
async def test_after_block_move_keeps_going_when_a_step_fails():
    with _World() as w:
        w.svc.notifier.board_changed.side_effect = RuntimeError("boom")
        await w.svc.after_block_move(w.hunt, w.hall)
        w.svc.notifier.sheet_moved.assert_awaited_once()


@pytest.mark.asyncio
async def test_after_block_move_refreshes_the_puzzles_own_matching_tab():
    """As after a solve move: the tab has a new page id."""
    with _World() as w:
        w.gdb.get_by_attr.return_value = None
        with patch.object(w.svc, "_schedule_own_matching_after_move") as matching:
            await w.svc.after_block_move(w.hunt, w.hall)
        matching.assert_called_once_with(w.hunt, w.hall)


# --- into and out of a group's file (stage 4) -----------------------------------

GROUP_TABS = [(100, "Plum Meta"), (41, "Kid"), (51, "Done"), (52, "Done notes")]


def _done_in_group():
    done = make_puzzle(id=5, name="Done", solved=True)
    done.google_sheet_id, done.google_page_id, done.shared_file = "PLUM", "51", True
    done.additional_sheets = [AdditionalSheetData(
        id=9, puzzle_id=5, puzzle_name="Done notes", google_page_id="52",
        google_sheet_id="PLUM")]
    return done


@pytest.mark.asyncio
async def test_into_a_group_file_the_block_lands_before_the_solved_tabs():
    with _World() as w:
        w.tabs_in["PLUM"] = GROUP_TABS
        w.pdb.get_all_from_hunt.return_value = [w.hall, *w.minis, _done_in_group()]
        result = await w.svc.move_block(w.hunt, w.hall, "group", "PLUM", now=NOW)

        assert result["ok"] is True
        # Done's tabs start at index 2: Hall's five tabs take 2, 3, 4, 5, 6 in order.
        assert [(c.args[0], c.args[3], c.kwargs["index"])
                for c in w.cog.copy_tab.await_args_list] == [
            ("11", "PLUM", 2), ("12", "PLUM", 3), ("21", "PLUM", 4), ("31", "PLUM", 5),
            ("99", "PLUM", 6)]
        assert [(o.google_sheet_id, o.shared_file) for o in (w.hall, *w.minis)] == [
            ("PLUM", True)] * 3
        assert w.moves.record_done.call_args_list[0] == call(
            10, 1, "move", "OWN", "11", "own", "PLUM", "1011", NOW)
        w.cog.new_empty_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_into_a_group_file_with_nothing_solved_the_block_is_appended():
    with _World() as w:
        w.tabs_in["PLUM"] = GROUP_TABS[:2]
        w.pdb.get_all_from_hunt.return_value = [w.hall, *w.minis]
        await w.svc.move_block(w.hunt, w.hall, "group", "PLUM", now=NOW)
        assert {c.kwargs["index"] for c in w.cog.copy_tab.await_args_list} == {None}


@pytest.mark.asyncio
async def test_a_solved_puzzle_is_collected_into_a_group_file_at_the_end():
    with _World() as w:
        w.hall.solved = True
        w.tabs_in["PLUM"] = GROUP_TABS
        result = await w.svc.move_block(w.hunt, w.hall, "group", "PLUM", now=NOW)

        assert result["ok"] is True
        assert {c.kwargs["index"] for c in w.cog.copy_tab.await_args_list} == {None}
        # Nothing reads the file to find a place among the open tabs.
        w.pdb.get_all_from_hunt.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("in_file, kind, to_kind, to_id", [
    ("PLUM", "group", "own", None),         # out of a group's file
    ("PLUM", "group", "group", "OTHER"),    # from one group's file to another
    ("", None, "group", "PLUM"),            # a tab of the hunt's spreadsheet
])
async def test_a_solved_puzzle_moves_nowhere_else(in_file, kind, to_kind, to_id):
    with _World(in_file=in_file, source_tabs=OWN_TABS) as w:
        w.files.kind_of.side_effect = lambda hunt_id, sid: kind if sid else None
        w.hall.solved = True
        assert await w.svc.move_block(w.hunt, w.hall, to_kind, to_id, now=NOW) == {
            "ok": False, "reason": "solved"}
        w.untouched()


@pytest.mark.asyncio
async def test_leaving_a_group_file_takes_only_the_block_and_is_no_longer_shared():
    tabs = [(100, "Plum Meta"), *OWN_TABS]
    with _World(in_file="PLUM", source_tabs=tabs) as w:
        w.files.kind_of.side_effect = lambda hunt_id, sid: "group" if sid == "PLUM" else None
        for owner in (w.hall, *w.minis):
            owner.shared_file = True
        result = await w.to_own()

        assert result["ok"] is True
        # Scratch (99) and Plum Meta (100) are not Hall's: they stay.
        assert [c.args[0] for c in w.cog.copy_tab.await_args_list] == ["11", "12", "21", "31"]
        w.cog.delete_tabs.assert_awaited_once_with("PLUM", ["11", "12", "21", "31"])
        assert w.cog.write_stub_tab.await_args.args[:2] == ("PLUM", "Moved: Hall")
        assert [(o.google_sheet_id, o.shared_file) for o in (w.hall, *w.minis)] == [
            ("NEWFILE", False)] * 3
        assert w.moves.schedule.call_args.kwargs["from_kind"] == "group"


@pytest.mark.asyncio
async def test_a_target_moved_into_a_group_file_lands_with_the_targets_at_the_left():
    """User, 2026-12-25: in a file with several target puzzles they stay
    together at the far left. Plum Meta is at index 0, so Hall's block starts
    at 1, ahead of Kid, not just before the solved tabs."""
    with _World() as w:
        w.tabs_in["PLUM"] = GROUP_TABS
        w.hall.is_target = True
        plum_meta = make_puzzle(id=100, name="Plum Meta", is_target=True)
        plum_meta.google_sheet_id, plum_meta.google_page_id = "PLUM", "100"
        plum_meta.additional_sheets = []
        w.pdb.get_all_from_hunt.return_value = [w.hall, *w.minis, plum_meta, _done_in_group()]
        w.pdb.get_minis.side_effect = lambda pid: w.minis if pid == 1 else []

        result = await w.svc.move_block(w.hunt, w.hall, "group", "PLUM", now=NOW)

        assert result["ok"] is True
        assert [c.kwargs["index"] for c in w.cog.copy_tab.await_args_list] == [1, 2, 3, 4, 5]


@pytest.mark.asyncio
async def test_after_block_move_tells_open_tabs_before_the_roll_ups():
    with _World() as w:
        w.hall.tags = [7]
        w.gdb.get_by_attr.side_effect = lambda **kw: MagicMock(id=7) if kw.get("id") == 7 else None
        order = []
        w.svc.notifier.sheet_moved = AsyncMock(side_effect=lambda *a: order.append("open tabs"))
        with patch.object(w.svc, "refresh_target",
                          new=AsyncMock(side_effect=lambda *a: order.append("roll-up"))), \
             patch.object(w.svc, "refresh_parent_rollup", new=AsyncMock()):
            await w.svc.after_block_move(w.hunt, w.hall)
    assert order == ["open tabs", "roll-up"]
