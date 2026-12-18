"""PuzzleService.refresh_given_matching_tab: a puzzle's own matching tab for its
given answers, made beside its tab, recorded as an extra, reconciled lower then upper.

Mocked DAOs and a mocked sheet cog. Soup Test (id 1, page 500) holds given ARIEL
(placed on Split Pea's hidden group 101) and BAKER; its minis are Split Pea (#1,
id 11) and Oxtail (#2, id 12). A new matching tab gets page 42.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core.matching import GIVEN_LAYOUT
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_hunt, make_puzzle, make_round

LOWER, UPPER = "GivenAnswers 42", "GivenMinis 42"
# Spelled out, not built from the code's helper: the wording is what a person reads.
MINIS_TABLE_PROBLEM = ("The matching tab's minis table has been renamed or deleted, so it wasn't updated. "
                       "Rename it back to GivenMinis 42, or delete the tab and it will be made again "
                       "(notes typed on it are lost).")


def _tables(*names):
    return [{"name": n, "tableId": f"t-{n}"} for n in names]


def _tab(page, title="Matching (Soup Test)", tables=None):
    # Every tab sits at index 5, so a new tab beside the puzzle's own goes at 6.
    return {"properties": {"sheetId": page, "title": title, "index": 5},
            "tables": tables if tables is not None else _tables(UPPER, LOWER)}


class Soup:
    def __init__(self, *, given=True, minis=True):
        self.hunt = make_hunt()
        self.parent = make_puzzle(id=1, name="Soup Test")
        self.parent.google_page_id = "500"
        self.parent.given_answers = ([
            AnswerData(id=5, answer="ariel", position=0, placements=[101]),
            AnswerData(id=6, answer="baker", position=1, placements=[]),
        ] if given else [])
        self.split_pea = make_puzzle(id=11, name="Split Pea", mini_of=1)
        self.oxtail = make_puzzle(id=12, name="Oxtail", mini_of=1)
        self.minis = [self.split_pea, self.oxtail] if minis else []
        group = make_round(id=101, target_puzzle_id=11, category_id=None)
        group.expected_feeding_answers = 2
        group.expected_feeding_answers_confirmed = True
        self.groups = {11: group} if minis else {}
        self.extra = None   # the matching AdditionalSheetData, when there is one

    def db(self):
        pdb = MagicMock()
        pdb.get_by_attr.side_effect = lambda id: {1: self.parent, 11: self.split_pea,
                                                   12: self.oxtail}.get(id)
        pdb.get_minis.side_effect = lambda pid: list(self.minis) if pid == 1 else []
        gdb = MagicMock()
        gdb.get_given_groups.side_effect = lambda pid: dict(self.groups) if pid == 1 else {}
        sdb = MagicMock()
        sdb.get_given_matching.side_effect = lambda pid: self.extra if pid == 1 else None
        return pdb, gdb, sdb


def _gsheet(lists):
    """A sheet cog whose sheet_list answers each of *lists* (sheet lists) in turn."""
    g = MagicMock()
    g.spreadsheet_of = MagicMock(side_effect=lambda o: "SOLVED" if o.on_solved_sheet else "SS")
    g.sheet_list = AsyncMock(side_effect=[{"sheets": s} for s in lists])
    # The index and title are computed from the one read under the puzzle's lock,
    # by the cog's own rules; the reading helpers are never called.
    g._sheet_index_of = GoogleSheets._sheet_index_of
    g._unique_name = GoogleSheets._unique_name
    g.get_puzzle_sheet_index = AsyncMock(side_effect=AssertionError("reads again"))
    g.get_unique_tab_name = AsyncMock(side_effect=AssertionError("reads again"))
    g._values_get = AsyncMock(return_value={})
    g._extra_tab_title = GoogleSheets._extra_tab_title
    g.create_blank_tab = AsyncMock(return_value=42)
    g.ensure_matching_tab = AsyncMock(return_value=(7, 8))
    g.write_matching_header_rows = AsyncMock()
    g.reconcile_table = AsyncMock(return_value=True)
    # The minis' own Tables (stage 5) are tests/test_given_mini_tables.py's.
    g.render_given_table = AsyncMock(return_value=True)
    g.batch_update = AsyncMock()
    g.delete_sheet = AsyncMock()
    return g


def _svc(g):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    return PuzzleService(bot)


async def _refresh(soup, g, **kw):
    pdb, gdb, sdb = soup.db()
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        problems = await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent, **kw)
    return problems, sdb


def _matching_extra(page="42", **kw):
    return AdditionalSheetData(id=77, puzzle_id=1, puzzle_name="Matching", google_page_id=page,
                               tab_title="Matching (Soup Test)", given_matching=True, **kw)


async def test_first_refresh_makes_the_tab_after_the_puzzles_own_and_records_the_extra():
    soup = Soup()
    own = [_tab(500, "Soup Test", [])]
    g = _gsheet([own, own, [_tab(500, "Soup Test", []), _tab(42)]])
    problems, sdb = await _refresh(soup, g)
    assert problems == []
    g.create_blank_tab.assert_awaited_once_with("SS", "Matching (Soup Test)", 6)
    g.ensure_matching_tab.assert_awaited_once_with(42, "SS", layout=GIVEN_LAYOUT,
                                                   upper_name=UPPER, lower_name=LOWER)
    sdb.commit.assert_called_once()
    saved = sdb.commit.call_args.args[0]
    assert (saved.puzzle_id, saved.puzzle_name, saved.google_page_id, saved.tab_title,
            saved.given_matching, saved.solver_tab, saved.google_sheet_id,
            saved.on_solved_sheet) == \
           (1, "Matching", "42", "Matching (Soup Test)", True, False, "", False)
    # Read once, once under the puzzle's lock (the re-check, the index and the
    # title), and again after making the tab; the reconciles use that last read.
    assert g.sheet_list.await_count == 3
    snap = g.reconcile_table.await_args_list[0].kwargs["sheet_snapshot"]
    assert [s["properties"]["sheetId"] for s in snap] == [500, 42]


async def test_the_row_is_committed_only_after_the_tab_is_prepared_and_a_failure_deletes_the_tab():
    soup = Soup()
    g = _gsheet([[_tab(500, "Soup Test", [])], [_tab(500, "Soup Test", [])]])
    g.ensure_matching_tab.side_effect = RuntimeError("Sheets 500")
    pdb, gdb, sdb = soup.db()
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        with pytest.raises(RuntimeError, match="Sheets 500"):
            await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent)
    g.delete_sheet.assert_awaited_once_with(42, "SS")
    sdb.commit.assert_not_called()
    g.reconcile_table.assert_not_awaited()


async def test_lower_table_is_reconciled_before_the_upper_with_the_right_shapes():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    problems, _sdb = await _refresh(soup, g)
    assert problems == []
    calls = g.reconcile_table.await_args_list
    assert [c.kwargs["table_name"] for c in calls] == [LOWER, UPPER]
    assert [(c.kwargs["data_col_count"], c.kwargs["numeric_cols"], c.kwargs["whole_rows"])
            for c in calls] == [(4, (2,), True), (6, (3, 5), True)]
    assert calls[0].kwargs["desired_rows"] == [["a:5", "ARIEL", 5, "Split Pea"],
                                               ["a:6", "BAKER", 5, ""]]
    upper_rows = calls[1].kwargs["desired_rows"]
    assert [r[0] for r in upper_rows] == ["m:11", "m:12"]
    assert [r[1].text for r in upper_rows] == ["Split Pea", "Oxtail"]
    assert upper_rows[0][3:] == [1, "2", 1]
    for c in calls:
        assert (c.kwargs["page_id"], c.kwargs["spreadsheet_id"], c.kwargs["skip_unchanged"]) == \
               (42, "SS", True)
        assert c.kwargs["sheet_snapshot"] == [_tab(42)]
    g.sheet_list.assert_awaited_once_with("SS")


async def test_no_given_answers_and_no_extra_makes_no_sheets_call():
    soup = Soup(given=False)
    g = _gsheet([])
    problems, sdb = await _refresh(soup, g)
    assert problems == []
    g.sheet_list.assert_not_awaited()
    g.create_blank_tab.assert_not_awaited()
    g.reconcile_table.assert_not_awaited()
    sdb.commit.assert_not_called()


async def test_given_answers_gone_but_the_extra_kept_still_refreshes_and_empties_the_lower_table():
    soup = Soup(given=False)
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    problems, _sdb = await _refresh(soup, g)
    assert problems == []
    g.create_blank_tab.assert_not_awaited()
    lower = g.reconcile_table.await_args_list[0].kwargs
    assert (lower["table_name"], lower["desired_rows"]) == (LOWER, [])


async def test_a_tab_deleted_by_hand_is_made_again_and_the_extra_updated_not_duplicated():
    soup = Soup()
    soup.extra = _matching_extra(page="900")
    soup.extra.tab_title = "Matching (Old Name)"
    gone = [_tab(500, "Soup Test", [])]
    # Read, read again under the puzzle's lock (still gone), read after making it.
    g = _gsheet([gone, gone, [_tab(500, "Soup Test", []), _tab(42)]])
    problems, sdb = await _refresh(soup, g)
    assert problems == []
    g.create_blank_tab.assert_awaited_once_with("SS", "Matching (Soup Test)", 6)
    sdb.commit.assert_called_once()
    saved = sdb.commit.call_args.args[0]
    assert saved is soup.extra and saved.id == 77
    assert (saved.google_page_id, saved.tab_title, saved.given_matching) == \
           ("42", "Matching (Soup Test)", True)
    sdb.delete.assert_not_called()


async def test_a_tab_a_solve_moved_meanwhile_is_not_made_again():
    """The first read found no tab at the stored page; under the puzzle's lock the
    row names the page the (lock-holding) solve moved it to, and it is there."""
    soup = Soup()
    soup.extra = _matching_extra(page="900")
    moved = _matching_extra(page="42", on_solved_sheet=True)
    pdb, gdb, sdb = soup.db()
    sdb.get_given_matching.side_effect = [soup.extra, moved]
    g = _gsheet([[_tab(500, "Soup Test", [])], [_tab(42)], [_tab(42)]])
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        problems = await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent)
    assert problems == []
    g.create_blank_tab.assert_not_awaited()
    g.ensure_matching_tab.assert_not_awaited()
    sdb.commit.assert_not_called()
    assert [c.args for c in g.sheet_list.await_args_list] == [("SS",), ("SOLVED",), ("SOLVED",)]
    assert [(c.kwargs["page_id"], c.kwargs["spreadsheet_id"])
            for c in g.reconcile_table.await_args_list] == [(42, "SOLVED"), (42, "SOLVED")]


async def test_a_solver_tab_row_the_poller_made_for_the_new_page_is_taken_over():
    """Ruling 12: if the files-mode poller registered the new tab as a solver's
    before the row was committed, that row becomes the matching extra."""
    soup = Soup()
    poller_row = AdditionalSheetData(id=88, puzzle_id=1, puzzle_name="Matching (Soup Test)",
                                     google_page_id="42", google_sheet_id="",
                                     tab_title="Matching (Soup Test)", solver_tab=True)
    reads = {"n": 0}
    pdb, gdb, sdb = soup.db()

    def get_by_attr(id):
        if id == 1:
            reads["n"] += 1
            if reads["n"] >= 3:      # the re-read after the tab was made
                soup.parent.additional_sheets = [poller_row]
            return soup.parent
        return None
    pdb.get_by_attr.side_effect = get_by_attr
    g = _gsheet([[_tab(500, "Soup Test", [])], [_tab(500, "Soup Test", [])],
                 [_tab(500, "Soup Test", []), _tab(42)]])
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent)
    sdb.commit.assert_called_once()
    saved = sdb.commit.call_args.args[0]
    assert saved is poller_row
    assert (saved.id, saved.given_matching, saved.solver_tab, saved.puzzle_name) == \
           (88, True, False, "Matching")


async def test_making_the_tab_holds_the_puzzles_lock():
    """The files-mode tab poller holds the owner's lock while it lists the file's
    tabs, so the tab is never seen before its row."""
    from bot.core.locks import _PUZZLE_LOCKS
    soup = Soup()
    held = []
    g = _gsheet([[_tab(500, "Soup Test", [])], [_tab(500, "Soup Test", [])],
                 [_tab(500, "Soup Test", []), _tab(42)]])

    async def create(*a):
        held.append(_PUZZLE_LOCKS[1].locked())
        return 42
    g.create_blank_tab.side_effect = create
    pdb, gdb, sdb = soup.db()

    def commit(sheet):
        held.append(_PUZZLE_LOCKS[1].locked())
    sdb.commit.side_effect = commit
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent)
    assert held == [True, True]


async def test_an_existing_tab_is_not_prepared_again():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    await _refresh(soup, g)
    g.create_blank_tab.assert_not_awaited()
    g.ensure_matching_tab.assert_not_awaited()
    g.write_matching_header_rows.assert_not_awaited()
    g.batch_update.assert_not_awaited()


async def test_an_existing_tab_with_no_tables_at_all_is_prepared_again_without_a_new_tab():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42, tables=[])], [_tab(42)]])
    problems, sdb = await _refresh(soup, g)
    assert problems == []
    g.create_blank_tab.assert_not_awaited()
    # Only once nothing is left where the old rows were.
    g._values_get.assert_awaited_once_with("SS", "'Matching (Soup Test)'!A4:H60")
    g.ensure_matching_tab.assert_awaited_once_with(42, "SS", layout=GIVEN_LAYOUT,
                                                   upper_name=UPPER, lower_name=LOWER)
    sdb.commit.assert_not_called()
    assert g.reconcile_table.await_args_list[0].kwargs["sheet_snapshot"] == [_tab(42)]


async def test_a_tab_whose_tables_are_gone_but_whose_cells_remain_is_left_alone():
    """A solver deleted both Tables, or made them ranges: the rows are still
    there, so nothing is written over them and one problem line says so."""
    soup = Soup()
    soup.extra = _matching_extra()
    # A second sheet list, so that a wrong re-prepare would run on and be seen.
    g = _gsheet([[_tab(42, tables=[])], [_tab(42)]])
    g._values_get.return_value = {"values": [["key", "Mini"], [], ["m:11", "Split Pea"]]}
    problems, sdb = await _refresh(soup, g)
    assert problems == ["The matching tab has lost its tables, so nothing on it was updated. To start it again, delete the tab and it will be made again (notes typed on it are lost)."]
    g._values_get.assert_awaited_once_with("SS", "'Matching (Soup Test)'!A4:H60")
    g.ensure_matching_tab.assert_not_awaited()
    g.write_matching_header_rows.assert_not_awaited()
    g.reconcile_table.assert_not_awaited()
    g.batch_update.assert_not_awaited()
    g.create_blank_tab.assert_not_awaited()
    sdb.commit.assert_not_called()


async def test_a_tab_with_tables_is_never_read_for_leftovers():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    await _refresh(soup, g)
    g._values_get.assert_not_awaited()


async def test_one_table_missing_is_a_problem_line_and_the_other_is_still_reconciled():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42, tables=_tables(LOWER))]])
    problems, _sdb = await _refresh(soup, g)
    assert problems == [MINIS_TABLE_PROBLEM]
    assert [c.kwargs["table_name"] for c in g.reconcile_table.await_args_list] == [LOWER]
    g.ensure_matching_tab.assert_not_awaited()


async def test_a_table_left_named_for_another_page_is_renamed_and_written():
    soup = Soup()
    soup.extra = _matching_extra()
    stale = {"name": "GivenMinis 900", "tableId": "t-up"}
    g = _gsheet([[_tab(42, tables=[stale, {"name": LOWER, "tableId": "t-low"}])]])
    problems, _sdb = await _refresh(soup, g)
    assert problems == []
    g.batch_update.assert_awaited_once_with({"requests": [{"updateTable": {
        "table": {"tableId": "t-up", "name": UPPER}, "fields": "name"}}]}, "SS")
    assert [c.kwargs["table_name"] for c in g.reconcile_table.await_args_list] == [LOWER, UPPER]
    # The snapshot the reconciles read carries the new name.
    assert stale["name"] == UPPER


async def test_a_table_named_for_another_page_with_a_clash_suffix_is_renamed():
    """copyTo appends "_2" when the destination already holds the name: that
    is still the bot's Table, named for another page."""
    soup = Soup()
    soup.extra = _matching_extra(page="777")
    stale = {"name": "GivenAnswers 900_2", "tableId": "t-low"}
    g = _gsheet([[_tab(777, tables=[{"name": "GivenMinis 777", "tableId": "t-up"}, stale])]])
    problems, _sdb = await _refresh(soup, g)
    assert problems == []
    g.batch_update.assert_awaited_once_with({"requests": [{"updateTable": {
        "table": {"tableId": "t-low", "name": "GivenAnswers 777"}, "fields": "name"}}]}, "SS")
    assert stale["name"] == "GivenAnswers 777"


async def test_a_reconcile_that_finds_no_table_is_a_problem_line():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    g.reconcile_table.side_effect = [True, False]
    problems, _sdb = await _refresh(soup, g)
    assert problems == [MINIS_TABLE_PROBLEM]


async def test_the_extra_on_the_solved_spreadsheet_is_refreshed_there():
    soup = Soup()
    soup.parent.on_solved_sheet = True
    soup.extra = _matching_extra(on_solved_sheet=True)
    g = _gsheet([[_tab(42)]])
    await _refresh(soup, g)
    g.sheet_list.assert_awaited_once_with("SOLVED")
    assert all(c.kwargs["spreadsheet_id"] == "SOLVED" for c in g.reconcile_table.await_args_list)


async def test_a_new_tab_for_a_puzzle_on_the_solved_spreadsheet_goes_there():
    soup = Soup()
    soup.parent.on_solved_sheet = True
    g = _gsheet([[_tab(500, "Soup Test", [])], [_tab(500, "Soup Test", [])],
                 [_tab(500, "Soup Test", []), _tab(42)]])
    _problems, sdb = await _refresh(soup, g)
    g.create_blank_tab.assert_awaited_once_with("SOLVED", "Matching (Soup Test)", 6)
    # The index came from the solved spreadsheet's sheet list.
    assert [c.args for c in g.sheet_list.await_args_list] == [("SOLVED",)] * 3
    assert sdb.commit.call_args.args[0].on_solved_sheet is True
    assert all(c.kwargs["spreadsheet_id"] == "SOLVED" for c in g.reconcile_table.await_args_list)


async def test_a_files_hunt_puzzle_gets_the_tab_in_its_own_file():
    soup = Soup()
    soup.parent.google_sheet_id = "FILE1"
    g = _gsheet([[_tab(500, "Soup Test", [])], [_tab(500, "Soup Test", [])],
                 [_tab(500, "Soup Test", []), _tab(42)]])
    g.spreadsheet_of.side_effect = lambda o: o.google_sheet_id or "SS"
    _problems, sdb = await _refresh(soup, g)
    g.create_blank_tab.assert_awaited_once_with("FILE1", "Matching (Soup Test)", 6)
    assert sdb.commit.call_args.args[0].google_sheet_id == "FILE1"


async def test_a_puzzle_with_given_answers_and_no_minis_gets_an_empty_upper_table():
    soup = Soup(minis=False)
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    await _refresh(soup, g)
    lower, upper = (c.kwargs for c in g.reconcile_table.await_args_list)
    assert lower["desired_rows"] == [["a:5", "ARIEL", 5, ""], ["a:6", "BAKER", 5, ""]]
    assert (upper["table_name"], upper["desired_rows"]) == (UPPER, [])


async def test_rewrite_header_rows_writes_the_given_layout_and_turns_skip_unchanged_off():
    soup = Soup()
    soup.extra = _matching_extra()
    g = _gsheet([[_tab(42)]])
    await _refresh(soup, g, rewrite_header_rows=True)
    g.write_matching_header_rows.assert_awaited_once_with(42, "SS", layout=GIVEN_LAYOUT)
    assert [c.kwargs["skip_unchanged"] for c in g.reconcile_table.await_args_list] == \
           [False, False]


async def test_a_mini_is_refused():
    soup = Soup()
    g = _gsheet([])
    pdb, gdb, sdb = soup.db()
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        assert await _svc(g).refresh_given_matching_tab(soup.hunt, soup.split_pea) == []
    g.sheet_list.assert_not_awaited()
    sdb.get_given_matching.assert_not_called()


async def test_a_puzzle_gone_from_the_store_is_left_alone():
    soup = Soup()
    g = _gsheet([])
    pdb, gdb, sdb = soup.db()
    pdb.get_by_attr.side_effect = lambda id: None
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        assert await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent) == []
    g.sheet_list.assert_not_awaited()


async def test_remove_sheet_refuses_the_matching_extra():
    soup = Soup()
    matching_sheet = _matching_extra()
    other = AdditionalSheetData(id=78, puzzle_id=1, puzzle_name="Scratch", google_page_id="43")
    soup.parent.additional_sheets = [matching_sheet, other]
    g = _gsheet([])
    service = _svc(g)
    with patch("bot.core.puzzle_service.SheetsJsonDb") as sdb:
        with pytest.raises(RuntimeError, match="matching_sheet"):
            await service.remove_sheet(soup.hunt, soup.parent, matching_sheet.id)
        with pytest.raises(RuntimeError, match="matching_sheet"):
            await service.remove_sheet_by_index(soup.hunt, soup.parent, 1)
        g.delete_sheet.assert_not_awaited()
        sdb.delete.assert_not_called()
        assert soup.parent.additional_sheets == [matching_sheet, other]
        # The numbering is unchanged: the matching extra keeps its place.
        await service.remove_sheet_by_index(soup.hunt, soup.parent, 2)
    g.delete_sheet.assert_awaited_once_with("43", "SS")
    assert soup.parent.additional_sheets == [matching_sheet]


# -- Item: the tab is announced once made (pin + board), and the Sheets reads --


def _notifying_svc(g, *, board=None, pin=None):
    svc = _svc(g)
    svc.notifier = MagicMock()
    svc.notifier.board_changed = board or AsyncMock()
    svc.notifier.refresh_info = pin or AsyncMock()
    return svc


async def _refresh_with(svc, soup, guild="GUILD"):
    pdb, gdb, sdb = soup.db()
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb), \
            patch("bot.core.puzzle_service.voice._guild_for_hunt",
                  return_value=guild) as find_guild:
        problems = await svc.refresh_given_matching_tab(soup.hunt, soup.parent)
    return problems, sdb, find_guild


def _making():
    own = [_tab(500, "Soup Test", [])]
    return _gsheet([own, own, [_tab(500, "Soup Test", []), _tab(42)]])


async def test_a_tab_made_pushes_the_board_once_and_refreshes_the_parents_pin_after_the_locks():
    from bot.core.locks import _PUZZLE_LOCKS, _ROLLUP_LOCKS
    soup = Soup()
    held = []
    g = _making()

    async def board(hunt):
        held.append(("board", g.reconcile_table.await_count))

    async def pin(guild, hunt, puzzle):
        held.append((_PUZZLE_LOCKS[1].locked(), _ROLLUP_LOCKS[("given_matching", 1)].locked(),
                     g.reconcile_table.await_count))
    svc = _notifying_svc(g, board=AsyncMock(side_effect=board), pin=AsyncMock(side_effect=pin))
    problems, sdb, find_guild = await _refresh_with(svc, soup)
    assert problems == []
    svc.notifier.board_changed.assert_awaited_once_with(soup.hunt)
    svc.notifier.refresh_info.assert_awaited_once()
    guild, hunt, puzzle = svc.notifier.refresh_info.await_args.args
    assert (guild, hunt, puzzle.id) == ("GUILD", soup.hunt, 1)
    assert puzzle is soup.parent and puzzle.mini_of is None
    find_guild.assert_called_once_with(svc.bot, soup.hunt)
    # Announced only after both Tables were reconciled, with neither lock held.
    assert held == [("board", 2), (False, False, 2)]
    assert sdb.commit.call_count == 1


async def test_a_tab_remade_after_a_hand_delete_is_announced():
    soup = Soup()
    soup.extra = _matching_extra(page="900")
    gone = [_tab(500, "Soup Test", [])]
    svc = _notifying_svc(_gsheet([gone, gone, [_tab(500, "Soup Test", []), _tab(42)]]))
    await _refresh_with(svc, soup)
    svc.notifier.board_changed.assert_awaited_once_with(soup.hunt)
    svc.notifier.refresh_info.assert_awaited_once()


async def test_a_steady_refresh_announces_nothing():
    soup = Soup()
    soup.extra = _matching_extra()
    svc = _notifying_svc(_gsheet([[_tab(42)]]))
    problems, _sdb, _find = await _refresh_with(svc, soup)
    assert problems == []
    svc.notifier.board_changed.assert_not_awaited()
    svc.notifier.refresh_info.assert_not_awaited()


async def test_a_tab_a_solve_moved_meanwhile_announces_nothing():
    soup = Soup()
    soup.extra = _matching_extra(page="900")
    moved = _matching_extra(page="42", on_solved_sheet=True)
    svc = _notifying_svc(_gsheet([[_tab(500, "Soup Test", [])], [_tab(42)], [_tab(42)]]))
    pdb, gdb, sdb = soup.db()
    sdb.get_given_matching.side_effect = [soup.extra, moved]
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        await svc.refresh_given_matching_tab(soup.hunt, soup.parent)
    svc.notifier.board_changed.assert_not_awaited()
    svc.notifier.refresh_info.assert_not_awaited()


async def test_a_notifier_failure_never_fails_the_refresh(caplog):
    soup = Soup()
    g = _making()
    g.reconcile_table.side_effect = [True, False]
    svc = _notifying_svc(g, board=AsyncMock(side_effect=RuntimeError("redis down")),
                         pin=AsyncMock(side_effect=RuntimeError("discord down")))
    problems, _sdb, _find = await _refresh_with(svc, soup)
    assert problems == [MINIS_TABLE_PROBLEM]
    svc.notifier.board_changed.assert_awaited_once()
    svc.notifier.refresh_info.assert_awaited_once()
    assert "board push failed" in caplog.text and "pin refresh failed" in caplog.text


async def test_a_tab_made_is_announced_even_when_a_reconcile_then_raises():
    soup = Soup()
    g = _making()
    g.reconcile_table.side_effect = RuntimeError("Sheets 500")
    svc = _notifying_svc(g)
    with pytest.raises(RuntimeError, match="Sheets 500"):
        await _refresh_with(svc, soup)
    svc.notifier.board_changed.assert_awaited_once_with(soup.hunt)
    svc.notifier.refresh_info.assert_awaited_once()


async def test_no_guild_found_pushes_the_board_and_skips_the_pin():
    soup = Soup()
    svc = _notifying_svc(_making())
    await _refresh_with(svc, soup, guild=None)
    svc.notifier.board_changed.assert_awaited_once_with(soup.hunt)
    svc.notifier.refresh_info.assert_not_awaited()


async def test_making_the_tab_reads_the_sheet_list_three_times_in_all():
    """Before, a creation read the sheet list four times (five after a hand
    delete): once, then for the index, then for a unique title, then after making
    it. Now once before the lock, ONCE under it (re-check, index and title), and
    once after making it, for the reconciles."""
    for extra in (None, _matching_extra(page="900")):
        soup = Soup()
        soup.extra = extra
        g = _making()
        await _refresh(soup, g)
        assert g.sheet_list.await_count == 3
        g.get_puzzle_sheet_index.assert_not_awaited()
        g.get_unique_tab_name.assert_not_awaited()
        g.create_blank_tab.assert_awaited_once_with("SS", "Matching (Soup Test)", 6)


async def test_a_title_clash_gets_the_same_suffix_the_cog_gives():
    soup = Soup()
    own = [_tab(500, "Soup Test", []), _tab(9, "matching (soup test)", [])]
    g = _gsheet([own, own, own + [_tab(42, "Matching (Soup Test) (2)")]])
    await _refresh(soup, g)
    g.create_blank_tab.assert_awaited_once_with("SS", "Matching (Soup Test) (2)", 6)
    assert GoogleSheets._unique_name("Matching (Soup Test)", ["matching (soup test)"]) == \
           "Matching (Soup Test) (2)"


async def test_no_tab_titled_like_the_puzzle_falls_back_as_the_cog_does():
    soup = Soup()
    others = [_tab(500, "Elsewhere", [])]
    g = _gsheet([others, others, others + [_tab(42)]])
    await _refresh(soup, g)
    # One tab: INITIAL_OFFSET capped at the last index (0), so the new tab goes at 1.
    g.create_blank_tab.assert_awaited_once_with("SS", "Matching (Soup Test)", 1)


async def test_a_failed_commit_of_the_row_deletes_the_tab_just_made_and_raises():
    soup = Soup()
    g = _making()
    pdb, gdb, sdb = soup.db()
    sdb.commit.side_effect = RuntimeError("db gone")
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        with pytest.raises(RuntimeError, match="db gone"):
            await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent)
    g.delete_sheet.assert_awaited_once_with(42, "SS")
    g.reconcile_table.assert_not_awaited()


async def test_a_failed_delete_after_a_failed_commit_is_logged_and_the_commit_error_raised(caplog):
    soup = Soup()
    g = _making()
    g.delete_sheet.side_effect = RuntimeError("Sheets 503")
    pdb, gdb, sdb = soup.db()
    sdb.commit.side_effect = RuntimeError("db gone")
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        with pytest.raises(RuntimeError, match="db gone"):
            await _svc(g).refresh_given_matching_tab(soup.hunt, soup.parent)
    assert "could not delete the unrecorded tab 42" in caplog.text
