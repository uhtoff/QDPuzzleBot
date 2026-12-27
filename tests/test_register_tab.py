"""Registering a hand-added tab (user, 2026-12-27; spec 2026-12-27-register-sheet-design.md).

The rules are pure (bot.core.register_tabs); PuzzleService finds and registers;
bot.core.sheet_ops takes the locks for both edges."""
import asyncio
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import register_tabs, sheet_ops
from bot.core.puzzle_service import PuzzleService
from bot.store.mysqldb import (
    MySQLAdditionalSheetsDb, MySQLPuzzleJsonDb, MySQLSheetFileDb, MySQLTagGroupJsonDb,
)
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle

MAIN, SOLVED, PLUM, OWN = "SHEET1", "ARCHIVE1", "PLUMFILE", "OWNFILE"


# ---------------------------------------------------------------- pure rules

@pytest.mark.parametrize("title, expected", [
    ("Grid copy", "Grid copy"),
    ("Grid copy (Soup Test)", "Grid copy"),       # a wrong match put right
    ("Grid (v2) (Stew)", "Grid (v2)"),
    ("Grid (v2)", "Grid (v2)"),                   # not a puzzle's name
    ("(Stew)", "(Stew)"),                         # nothing would be left
])
def test_base_title_drops_only_a_trailing_puzzle_name(title, expected):
    assert register_tabs.base_title(title, ["Soup Test", "Stew"]) == expected


@pytest.mark.parametrize("title, expected", [
    ("soup test grid", 1),
    ("Copy of Soup Test II", 2),        # the longer name wins
    ("Souptest", None),                 # whole words only
    ("scratch", None),
    ("Twin work", None),                # two puzzles of that name: do not guess
    ("Q workings", None),               # too short a name to mean anything
])
def test_suggested_puzzle(title, expected):
    names = [(1, "Soup Test"), (2, "Soup Test II"), (3, "Twin"), (4, "TWIN"), (5, "Q")]
    assert register_tabs.suggest_puzzle(title, names) == expected


def test_registered_tab_is_told_from_one_the_poller_listed():
    assert register_tabs.is_registered(1, "Grid (Stew)", "Grid")
    assert not register_tabs.is_registered(1, "scratch", "scratch")
    assert not register_tabs.is_registered(1, None, "scratch")
    assert not register_tabs.is_registered(0, "Grid (Stew)", "Grid")     # the bot's own


# ------------------------------------------------------------------- a hunt

def _tab(page, title, **props):
    return {"properties": {"sheetId": page, "title": title, "index": 0, **props}}


class World:
    """A groups-style hunt: Stew's tab is in the hunt's spreadsheet, Plum One's
    in Plum's file, Lone has a file of its own, Done is on the solved one."""

    def __init__(self):
        self.books = {
            MAIN: [_tab(0, "REFERENCE"), _tab(10, "Stew"), _tab(11, "Grid copy"),
                   _tab(12, "Stew scratch"), _tab(13, "Loose"), _tab(14, "secret", hidden=True),
                   _tab(15, "Moved: Plum One"), _tab(16, "Evidence log")],
            SOLVED: [_tab(0, "Sheet1"), _tab(20, "Done"), _tab(21, "Done notes")],
            # Tab ids are only unique within one spreadsheet: 10 here is NOT Stew's.
            PLUM: [_tab(30, "Plum One"), _tab(10, "anagrams"), _tab(31, "Notes")],
            OWN: [_tab(40, "Lone"), _tab(41, "off the list")],
        }
        self.hunt = make_hunt(sheet_mode="groups", channel_id=0, evidence_sheet_page_id=16)
        self.stew = self._puzzle(1, "Stew", "10")
        self.plum = self._puzzle(2, "Plum One", "30", google_sheet_id=PLUM, shared_file=True)
        self.lone = self._puzzle(3, "Lone", "40", google_sheet_id=OWN)
        self.done = self._puzzle(4, "Done", "20", on_solved_sheet=True, solved=True)
        self.puzzles = [self.stew, self.plum, self.lone, self.done]
        self.loose = [AdditionalSheetData(id=90, hunt_id=10, google_page_id="13", puzzle_name="Loose")]
        self.ignored_files = set()
        self.calls = []
        self.prints = ["same", "same"]

        from bot.cogs.puzzles_gsheet import GoogleSheets
        g = self.gsheet = MagicMock(spec=GoogleSheets)
        g.sheet_list = AsyncMock(side_effect=self._list)
        g.spreadsheet_of = lambda o: o.google_sheet_id or (SOLVED if o.on_solved_sheet else MAIN)
        g._extra_tab_title = GoogleSheets._extra_tab_title
        g._unique_name = GoogleSheets._unique_name
        g._sheet_props_request = GoogleSheets._sheet_props_request
        g.change_tab_colour = lambda colour, page: {"colour": (colour, page)}
        g.batch_update = AsyncMock(side_effect=lambda body, spreadsheet_id=None:
                                   self.calls.append(("batch", spreadsheet_id, body["requests"])))
        g.tab_fingerprints = AsyncMock(side_effect=lambda sid, pages: {str(pages[0]): self.prints.pop(0)})
        g.get_puzzle_sheet_index = AsyncMock(return_value=4)
        g.copy_tab = AsyncMock(side_effect=self._copy)
        g.get_page_name_by_id = AsyncMock(side_effect=lambda page, sid: self.copied_title)
        g.delete_sheet_tab = AsyncMock(side_effect=lambda page, sid: self.calls.append(("delete", sid, page)))
        g._remove_copy = AsyncMock(side_effect=lambda *a: self.calls.append(("remove_copy", *a)))
        self.sheets_db = MagicMock(spec=MySQLAdditionalSheetsDb)
        self.sheets_db.get_by_hunt.side_effect = lambda _id: self.loose
        self.sheets_db.files_with_ignored_tabs.side_effect = lambda ids: self.ignored_files & set(ids)
        self.sheets_db.commit.side_effect = lambda s: self.calls.append(("commit", s))
        self.svc = PuzzleService(bot=MagicMock())
        self.svc.bot.get_cog.return_value = g
        self.svc.notifier = MagicMock(refresh_info=AsyncMock(), board_changed=AsyncMock())
        self.svc._announce_sheet = AsyncMock()

    @staticmethod
    def _puzzle(id, name, page, **attrs):
        p = make_puzzle(id=id, name=name, channel_id=100 + id)
        p.google_page_id = page
        for k, v in attrs.items():
            setattr(p, k, v)
        p.additional_sheets = []
        return p

    async def _list(self, sid):
        if sid not in self.books:
            raise RuntimeError("cannot read")
        return {"sheets": self.books[sid]}

    async def _copy(self, page, title, from_id, to_id, *, index=None):
        self.calls.append(("copy", page, from_id, to_id, index))
        self.copied_title = title
        return 777

    def __enter__(self):
        self.stack = ExitStack()
        # Specced: a call to a method the real store lacks fails here too.
        pdb, gdb, fdb = (MagicMock(spec=c) for c in (
            MySQLPuzzleJsonDb, MySQLTagGroupJsonDb, MySQLSheetFileDb))
        pdb.get_all_from_hunt.side_effect = lambda _id: self.puzzles
        pdb.get_by_attr.side_effect = lambda id: next((p for p in self.puzzles if p.id == id), None)
        gdb.get_all.return_value = [SimpleNamespace(name="Plum", google_sheet_id=PLUM)]
        fdb.group_files.return_value = [{"spreadsheet_id": PLUM, "notes_page_id": "31"}]
        for target, new in (
            ("bot.core.puzzle_service.PuzzleJsonDb", pdb), ("bot.core.sheet_ops.PuzzleJsonDb", pdb),
            ("bot.core.puzzle_service.TagGroupJsonDb", gdb),
            ("bot.core.puzzle_service.SheetFilesDb", fdb),
            ("bot.core.puzzle_service.SheetsJsonDb", self.sheets_db),
        ):
            self.stack.enter_context(patch(target, new))
        self.stack.enter_context(patch.object(
            PuzzleService, "_pending_stub_places", staticmethod(lambda h: (set(), {"15"}))))
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    async def register(self, puzzle, sid, page):
        return await sheet_ops.register_tab(
            self.svc, None, self.hunt, puzzle.id if puzzle else None, sid, page, added_by="Russ")

    def committed(self):
        return [c[1] for c in self.calls if c[0] == "commit"]

    def kinds(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def world():
    with World() as w:
        yield w


# ------------------------------------------------------------------ finding

async def test_find_lists_only_tabs_nobody_knows(world):
    tabs, unread = await world.svc.find_unregistered_tabs(world.hunt)
    assert unread == []
    assert [(t.spreadsheet_id, t.page_id, t.title, t.puzzle_id) for t in tabs] == [
        (MAIN, "11", "Grid copy", None),
        (MAIN, "12", "Stew scratch", 1),
        (SOLVED, "21", "Done notes", 4),
        (PLUM, "10", "anagrams", None),
    ]
    assert [t.place for t in tabs] == [
        "the hunt's spreadsheet", "the hunt's spreadsheet", "the solved spreadsheet", "Plum's file"]
    assert OWN not in [c.args[0] for c in world.gsheet.sheet_list.await_args_list]


async def test_find_reads_an_own_file_once_a_tab_was_taken_off_its_list(world):
    world.ignored_files = {OWN}
    tabs, _ = await world.svc.find_unregistered_tabs(world.hunt)
    assert (OWN, "41", "Lone's file") in [(t.spreadsheet_id, t.page_id, t.place) for t in tabs]


async def test_find_for_a_puzzle_reads_its_own_file_first(world):
    tabs, _ = await world.svc.find_unregistered_tabs(world.hunt, world.lone)
    assert (tabs[0].spreadsheet_id, tabs[0].page_id) == (OWN, "41")


async def test_a_file_that_cannot_be_read_is_named_and_the_rest_listed(world):
    del world.books[PLUM]
    tabs, unread = await world.svc.find_unregistered_tabs(world.hunt)
    assert unread == ["Plum's file"]
    assert {t.spreadsheet_id for t in tabs} == {MAIN, SOLVED}


async def test_unreadable_records_list_nothing(world):
    world.sheets_db.get_by_hunt.side_effect = RuntimeError("db down")
    with pytest.raises(RuntimeError, match="db down"):
        await world.svc.find_unregistered_tabs(world.hunt)


# -------------------------------------------------------------- registering

async def test_a_tab_in_the_puzzles_spreadsheet_is_renamed_where_it_is(world):
    result = await world.register(world.stew, MAIN, "11")
    assert world.calls[0] == ("batch", MAIN, [
        {"updateSheetProperties": {"properties": {"sheetId": 11, "title": "Grid copy (Stew)"},
                                   "fields": "title"}}])
    assert world.kinds() == ["batch", "commit"]
    [sheet] = world.committed()
    assert (sheet.puzzle_id, sheet.puzzle_name, sheet.tab_title, sheet.google_page_id,
            sheet.google_sheet_id, sheet.on_solved_sheet, sheet.solver_tab) == (
        1, "Grid copy", "Grid copy (Stew)", "11", "", False, True)
    assert world.stew.additional_sheets == [sheet]
    assert (result.moved, result.original_left) == (False, False)
    world.svc.notifier.refresh_info.assert_awaited_once_with(None, world.hunt, world.stew)


async def test_a_tab_elsewhere_is_copied_saved_and_only_then_deleted(world):
    result = await world.register(world.plum, MAIN, "11")
    assert world.kinds() == ["copy", "commit", "delete"]
    assert world.calls[0] == ("copy", 11, MAIN, PLUM, 5)       # beside the puzzle's tab
    assert world.calls[2] == ("delete", MAIN, 11)
    [sheet] = world.committed()
    assert (sheet.google_page_id, sheet.google_sheet_id, sheet.tab_title) == (
        "777", PLUM, "Grid copy (Plum One)")
    assert result.moved and not result.original_left
    assert "link is new" in world.svc._announce_sheet.await_args.kwargs["note"]


async def test_typing_during_the_copy_refuses_and_keeps_the_original(world):
    world.prints = ["before", "after"]
    with pytest.raises(RuntimeError, match="tab_being_edited"):
        await world.register(world.plum, MAIN, "11")
    assert world.kinds() == ["copy", "remove_copy"]


async def test_a_row_that_cannot_be_saved_keeps_the_original(world):
    world.sheets_db.commit.side_effect = RuntimeError("db down")
    with pytest.raises(RuntimeError, match="db down"):
        await world.register(world.plum, MAIN, "11")
    assert world.kinds() == ["copy", "remove_copy"]
    assert world.plum.additional_sheets == []


async def test_an_original_that_cannot_be_deleted_is_reported_not_raised(world):
    world.gsheet.delete_sheet_tab.side_effect = RuntimeError("no")
    result = await world.register(world.plum, MAIN, "11")
    assert result.original_left
    assert len(world.committed()) == 1


async def test_a_solved_puzzles_tab_goes_green_on_the_side_it_is_on(world):
    await world.register(world.done, SOLVED, "21")
    [(_, sid, requests)] = [c for c in world.calls if c[0] == "batch"]
    assert sid == SOLVED and {"colour": ("green", 21)} in requests
    assert world.committed()[0].on_solved_sheet is True


async def test_a_moved_tab_goes_green_too(world):
    await world.register(world.done, MAIN, "11")
    assert ("batch", SOLVED, [{"colour": ("green", 777)}]) in world.calls


async def test_a_wrong_match_put_right_carries_one_puzzle_name(world):
    world.books[MAIN][2] = _tab(11, "Grid copy (Plum One)")
    await world.register(world.stew, MAIN, "11")
    assert world.committed()[0].tab_title == "Grid copy (Stew)"


async def test_a_taken_title_gets_a_number(world):
    world.books[MAIN].append(_tab(17, "Grid copy (Stew)"))
    await world.register(world.stew, MAIN, "11")
    assert world.committed()[0].tab_title == "Grid copy (Stew) (2)"


async def test_the_hunt_takes_a_tab_from_a_groups_file_into_the_main_spreadsheet(world):
    world.svc._open_hunt_sheet_thread = AsyncMock()
    world.svc._refresh_hunt_pin = AsyncMock()
    result = await world.register(None, PLUM, "10")
    assert world.calls[0] == ("copy", 10, PLUM, MAIN, None)
    [sheet] = world.committed()
    assert (sheet.hunt_id, sheet.puzzle_id, sheet.puzzle_name, sheet.google_page_id,
            sheet.solver_tab) == (10, None, "anagrams", "777", True)
    assert result.moved
    world.svc._open_hunt_sheet_thread.assert_awaited_once()
    world.svc._refresh_hunt_pin.assert_awaited_once()


async def test_the_hunt_leaves_a_tab_of_the_main_spreadsheet_as_it_is(world):
    world.svc._refresh_hunt_pin = AsyncMock()
    await world.register(None, MAIN, "11")
    assert world.kinds() == ["commit"]


@pytest.mark.parametrize("sid, page", [
    (MAIN, "10"),            # Stew's own tab
    (MAIN, "13"),            # a hunt working sheet
    (MAIN, "999"),           # gone
    ("SOMEONE-ELSES", "1"),  # not one of this hunt's spreadsheets
    (OWN, "41"),             # another puzzle's own file, nothing taken off its list
])
async def test_a_tab_that_is_not_free_is_refused_and_nothing_written(world, sid, page):
    with pytest.raises(RuntimeError, match="tab_not_found"):
        await world.register(world.stew, sid, page)
    assert world.calls == []


async def test_a_puzzle_of_another_hunt_or_with_no_sheet_is_refused(world):
    world.lone.hunt_id = 99
    with pytest.raises(RuntimeError, match="puzzle_not_found"):
        await world.register(world.lone, MAIN, "11")
    world.stew.google_page_id = ""
    with pytest.raises(RuntimeError, match="puzzle_has_no_sheet"):
        await world.register(world.stew, MAIN, "11")
    assert world.calls == []


async def test_two_people_cannot_give_one_tab_to_two_puzzles(world):
    """Different puzzles, so different puzzle locks: the hunt's register lock is
    what makes the second see the first's row."""
    real = world.gsheet.sheet_list.side_effect

    async def slow(sid):
        await asyncio.sleep(0)
        return await real(sid)
    world.gsheet.sheet_list.side_effect = slow
    results = await asyncio.gather(
        world.register(world.stew, MAIN, "11"), world.register(world.plum, MAIN, "11"),
        return_exceptions=True)
    assert [str(r) for r in results if isinstance(r, Exception)] == ["tab_not_found"]
    assert len(world.committed()) == 1


# ---------------------------------------------------- taking it off the list

async def test_taking_a_registered_hunt_sheet_off_the_list_keeps_its_tab(world):
    world.gsheet.delete_sheet = AsyncMock()
    world.svc._refresh_hunt_pin = AsyncMock()
    world.loose = [AdditionalSheetData(id=90, hunt_id=10, google_page_id="13", solver_tab=True),
                   AdditionalSheetData(id=91, hunt_id=10, google_page_id="17")]
    await world.svc.remove_hunt_sheet(world.hunt, 90)
    world.gsheet.delete_sheet.assert_not_awaited()
    world.sheets_db.delete.assert_called_once_with(90)
    await world.svc.remove_hunt_sheet(world.hunt, 91)       # the bot's own still goes
    world.gsheet.delete_sheet.assert_awaited_once()
