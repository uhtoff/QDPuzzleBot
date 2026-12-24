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
        self.cog.sheet_list = AsyncMock(return_value=_sheets(source_tabs))
        self.cog.copy_tab = AsyncMock(side_effect=lambda page, *a, **kw: int(page) + 1000)
        self.cog.new_empty_file = AsyncMock(return_value=("NEWFILE", [{"sheetId": 1}]))
        self.cog.finish_empty_file = AsyncMock()
        self.cog.write_stub_tab = AsyncMock(return_value=500)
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
        w.moves.schedule.assert_called_once_with(
            10, 1, "stub", "OWN", "", NOW + HOUR, from_kind="own", replace=False)
        w.moves.set_from_page.assert_called_once_with(70, 500)


@pytest.mark.asyncio
async def test_move_block_saves_then_records_the_stub_before_removing_originals():
    """A restart between any two steps must leave the database naming tabs that
    exist, and the worker knowing there is an old place to clear."""
    with _World() as w:
        await w.to_hunt()
        names = [c[0] for c in w.order.mock_calls]
        assert names.index("commit") < names.index("schedule") < names.index("delete_tabs")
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
            10, 1, "stub", "HUNT", "", NOW + HOUR, from_kind="hunt", replace=False)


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
async def test_a_stub_that_cannot_be_written_does_not_undo_the_move():
    """Leaving a shared file: the originals still go (nobody may keep typing
    there). The stub row stays, with no tab to remove."""
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.cog.write_stub_tab.side_effect = RuntimeError("sheets 500")
        result = await w.to_own()
        assert result["ok"] is True
        w.cog.delete_tabs.assert_awaited_once_with("HUNT", ["11", "12", "21", "31"])
        w.moves.set_from_page.assert_not_called()


@pytest.mark.asyncio
async def test_an_own_file_with_no_stub_keeps_its_tabs_for_the_worker_to_delete():
    """A spreadsheet cannot be emptied, so without the stub the old tabs stay
    until the file is deleted with the stub row."""
    with _World() as w:
        w.cog.write_stub_tab.side_effect = RuntimeError("sheets 500")
        result = await w.to_hunt()
        assert result["ok"] is True
        w.cog.delete_tabs.assert_not_awaited()
        w.moves.schedule.assert_called_once()


# --- undo: moving back inside the hour -----------------------------------------

@pytest.mark.asyncio
async def test_undo_to_own_reuses_the_stub_file():
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.moves.pending_stubs.return_value = [
            {"id": 60, "from_sheet_id": "OLDOWN", "from_page_id": "500", "from_kind": "own"}]
        result = await w.to_own()
        assert result["url"] == "https://docs.google.com/spreadsheets/d/OLDOWN/edit#gid=1011"
        w.cog.new_empty_file.assert_not_awaited()
        w.cog.finish_empty_file.assert_not_awaited()
        assert w.cog.copy_tab.await_args_list[0] == call("11", "Hall", "HUNT", "OLDOWN", index=0)
        # Its stub tab goes, and the file is no longer due to be deleted.
        assert call("OLDOWN", ["500"]) in w.cog.delete_tabs.await_args_list
        w.moves.mark_cancelled.assert_called_once_with(60, NOW)
        assert w.hall.google_sheet_id == "OLDOWN"


@pytest.mark.asyncio
async def test_an_own_stub_file_whose_stub_was_never_written_is_not_reused():
    """It still holds the old tabs: copying into it would double them."""
    with _World(in_file="", source_tabs=HUNT_TABS) as w:
        w.moves.pending_stubs.return_value = [
            {"id": 60, "from_sheet_id": "OLDOWN", "from_page_id": "", "from_kind": "own"}]
        await w.to_own()
        w.cog.new_empty_file.assert_awaited_once()
        w.moves.mark_cancelled.assert_not_called()


@pytest.mark.asyncio
async def test_moving_back_into_a_shared_file_removes_its_stub_tab():
    with _World() as w:
        w.moves.pending_stubs.return_value = [
            {"id": 61, "from_sheet_id": "HUNT", "from_page_id": "777", "from_kind": "hunt"},
            {"id": 62, "from_sheet_id": "ELSEWHERE", "from_page_id": "888", "from_kind": "group"}]
        await w.to_hunt()
        assert call("HUNT", ["777"]) in w.cog.delete_tabs.await_args_list
        w.moves.mark_cancelled.assert_called_once_with(61, NOW)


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
