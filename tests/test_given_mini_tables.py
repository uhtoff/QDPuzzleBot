"""Given answers stage 5: a mini's own Table of the given answers placed on it.

The rows (bot.core.matching.given_mini_rows), the sheet layer (a mini's Table is
two columns of the target band; a ready mini's header is shifted; its new tab is
made in the target layout), and the service (minis are made ready when their
parent has given answers, and kept in step by refresh_given_matching_tab).

Soup Test (id 1) holds given ARIEL (id 5, placed on Split Pea's hidden group 101)
and BAKER (id 6, unplaced); its minis are Split Pea (id 11, page 511) and Oxtail
(id 12, page 512).
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core import locks
from bot.core.matching import given_mini_rows
from bot.core.table_reconcile import place_in_order, plan_rows
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import AdditionalSheetData, PuzzleData
from tests.conftest import make_hunt, make_puzzle, make_round


# --- the rows ----------------------------------------------------------------

def _given():
    # Listed out of position order, and placed in an order that is neither.
    return [
        AnswerData(id=3, answer="carol", position=3, placements=[21]),
        AnswerData(id=1, answer="Ariel", position=1, placements=[21, 22]),
        AnswerData(id=2, answer="baker", position=2, placements=[22]),
        AnswerData(id=4, answer="delta", position=4, placements=[]),
    ]


def test_rows_are_the_answers_placed_on_this_mini_in_list_order():
    assert given_mini_rows(_given(), make_round(id=21, target_puzzle_id=11)) == \
        [["a:1", "ARIEL", 5], ["a:3", "CAROL", 5]]


def test_an_answer_on_two_minis_has_a_row_in_each_and_an_unplaced_one_in_neither():
    assert given_mini_rows(_given(), make_round(id=22, target_puzzle_id=12)) == \
        [["a:1", "ARIEL", 5], ["a:2", "BAKER", 5]]


def test_length_counts_letters_not_spaces():
    given = [AnswerData(id=9, answer="mock turtle", position=1, placements=[21])]
    assert given_mini_rows(given, make_round(id=21, target_puzzle_id=11)) == \
        [["a:9", "MOCK TURTLE", 10]]


def test_a_mini_with_no_group_or_nothing_placed_has_no_rows():
    assert given_mini_rows(_given(), None) == []
    assert given_mini_rows(_given(), make_round(id=23, target_puzzle_id=13)) == []


# --- the sheet layer ---------------------------------------------------------

def _cog():
    return GoogleSheets.__new__(GoogleSheets)


def _capture_batch(cog):
    calls = []

    async def fake(body, spreadsheet_id=None):
        calls.append(body)
        return {"replies": [{"addTable": {"table": {"tableId": "TID"}}}]}

    cog.batch_update = fake
    return calls


def _mini(ready, page="511"):
    p = make_puzzle(id=11, name="Split Pea", mini_of=1)
    p.google_page_id = page
    p.given_ready = ready
    return p


def _header_names(calls):
    hdr = next(r["updateCells"] for b in calls for r in b["requests"]
               if "updateCells" in r and "addTable" in [next(iter(x)) for x in b["requests"]])
    return ([next(iter(v["userEnteredValue"].values())) for v in hdr["rows"][0]["values"]],
            hdr["range"])


def test_a_minis_table_fills_the_band_under_the_contribution_name():
    cog = _cog()
    calls = _capture_batch(cog)
    asyncio.run(cog._add_contribution_table(511, header_row=3, **cog._own_table_kw(_mini(True))))
    add = next(r["addTable"]["table"] for b in calls for r in b["requests"] if "addTable" in r)
    assert add["name"] == "Contributions 511"
    # The whole four-column band: nothing in it is outside the Table.
    assert (add["range"]["startColumnIndex"], add["range"]["endColumnIndex"]) == (0, 4) \
        == (0, cog.CONTRIBUTION_WIDTH)
    names, rng = _header_names(calls)
    assert names == ["key", "Answer", "Length", "Notes"]
    assert (rng["startColumnIndex"], rng["endColumnIndex"], rng["startRowIndex"]) == (0, 4, 3)


def test_a_puzzle_that_is_not_a_mini_keeps_the_four_column_table():
    cog = _cog()
    assert cog._own_table_kw(make_puzzle(id=1, name="Soup Test")) == {}
    assert cog._own_table_header(make_puzzle(id=1, name="Soup Test")) == \
        ["key", "Source", "Type", "Content", "Image"]


def test_header_writes_shift_only_on_a_ready_minis_own_tab():
    cog = _cog()
    assert cog._header_shift(_mini(True), "511") == 1
    assert cog._header_shift(_mini(False), "511") == 0
    assert cog._header_shift(_mini(True), "999") == 0   # an extra sheet of the mini's


def test_a_ready_minis_new_tab_is_made_in_the_target_layout_and_a_plain_minis_is_not():
    for ready in (True, False):
        cog = _cog()
        cog.generate_puzzle_tab = AsyncMock()
        mini = _mini(ready, page="")
        asyncio.run(cog.add_new_puzzle_sheet(mini, 4))
        assert cog.generate_puzzle_tab.await_args.kwargs["is_target"] is ready


def test_a_ready_minis_generated_tab_carries_its_table_below_the_header():
    cog = _cog()
    calls = _capture_batch(cog)
    cog.create_blank_tab = lambda spreadsheet_id, name, index=None: 511
    cog.get_spreadsheet_id = lambda: "LIVE"

    async def _name(n, spreadsheet_id=None):
        return n
    cog.get_unique_tab_name = _name
    mini = _mini(True, page="")
    mini.url = "http://m"
    asyncio.run(cog.generate_puzzle_tab(mini, is_target=True))
    add = next(r["addTable"]["table"] for b in calls for r in b["requests"] if "addTable" in r)
    assert (add["range"]["startColumnIndex"], add["range"]["endColumnIndex"],
            add["range"]["startRowIndex"]) == (0, 4, 3)
    assert _header_names(calls)[0] == ["key", "Answer", "Length", "Notes"]


def test_render_reconciles_the_bots_three_columns_in_list_order_within_the_table():
    cog = _cog()
    order = []
    cog.spreadsheet_of = lambda p: "SS"

    async def ensure(puzzle, spreadsheet_id=None):
        order.append(("ensure", puzzle.id, spreadsheet_id))
        return ["snap"]
    cog._ensure_contribution_table = ensure
    cog.reconcile_table = AsyncMock(return_value=True)
    rows = [["a:5", "ARIEL", 5]]
    assert asyncio.run(cog.render_given_table(_mini(True), rows)) is True
    assert order == [("ensure", 11, "SS")]
    kw = cog.reconcile_table.await_args.kwargs
    # Three of the four columns are the bot's (Notes is not written); new rows
    # go in at their place in the list; the cells under the Table are greyed.
    assert kw == {"page_id": "511", "desired_rows": rows, "data_col_count": 3,
                  "numeric_cols": (2,), "grey_below": True, "in_order": True,
                  "table_name": "Contributions 511", "sheet_snapshot": ["snap"],
                  "spreadsheet_id": "SS", "skip_unchanged": True}
    # No whole_rows: a removed row must not take the solvers' cells beside it.
    assert "whole_rows" not in kw


def test_a_flag_read_from_the_database_as_1_still_shifts_the_header():
    # A TINYINT arrives as the int 1, and the sheet code tests `is True`.
    row = {"id": 11, "name": "Split Pea", "google_page_id": "511", "given_ready": 1}
    loaded = PuzzleData.import_dict(row)
    assert loaded.given_ready is True
    assert _cog()._header_shift(loaded, "511") == 1
    assert PuzzleData.import_dict({**row, "given_ready": 0}).given_ready is False


def test_a_laid_out_tab_that_still_has_its_table_is_not_touched_again():
    cog = _cog()
    calls = _capture_batch(cog)
    sheets = [{"properties": {"sheetId": 511, "title": "Split Pea"},
               "tables": [{"name": "Contributions 511", "tableId": "T"}]}]
    cog.sheet_list = AsyncMock(return_value={"sheets": sheets})
    cog.get_spreadsheet_id = lambda: "SS"
    cog.spreadsheet_of = lambda p: "SS"
    asyncio.run(cog.ensure_given_table(_mini(True)))
    assert calls == []          # no second insert of columns, no second Table


def test_a_ready_compact_mini_that_lost_its_table_gets_it_back_without_more_columns():
    cog = _cog()
    calls = _capture_batch(cog)
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 511, "title": "Split Pea"}}]})
    cog.get_spreadsheet_id = lambda: "SS"
    cog.spreadsheet_of = lambda p: "SS"

    async def _name(page_id, spreadsheet_id=None):
        return "Split Pea"
    cog.get_page_name_by_id = _name
    mini = _mini(True)
    mini.header_layout = "compact"
    asyncio.run(cog.ensure_given_table(mini))
    kinds = [next(iter(r)) for b in calls for r in b["requests"]]
    assert "insertDimension" not in kinds and "cutPaste" not in kinds
    assert kinds.count("addTable") == 1
    assert _header_names(calls)[0] == ["key", "Answer", "Length", "Notes"]


def test_a_plain_compact_minis_tab_is_promoted_once_with_the_minis_header():
    cog = _cog()
    calls = _capture_batch(cog)
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 511, "title": "Split Pea"}}]})
    cog.get_spreadsheet_id = lambda: "SS"
    cog.spreadsheet_of = lambda p: "SS"

    async def _name(page_id, spreadsheet_id=None):
        return "Split Pea"
    cog.get_page_name_by_id = _name
    mini = _mini(False)
    mini.header_layout = "compact"
    asyncio.run(cog.ensure_given_table(mini))
    assert len(calls) == 1      # one atomic batch
    kinds = [next(iter(r)) for r in calls[0]["requests"]]
    assert kinds.index("insertDimension") < kinds.index("addTable")
    add = next(r["addTable"]["table"]["range"] for r in calls[0]["requests"] if "addTable" in r)
    assert (add["startColumnIndex"], add["endColumnIndex"]) == (0, 4)


def test_a_plain_minis_tab_is_promoted_with_the_minis_header():
    cog = _cog()
    calls = _capture_batch(cog)
    cog.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 511, "title": "Split Pea"}}]})
    cog.get_spreadsheet_id = lambda: "SS"
    cog.spreadsheet_of = lambda p: "SS"

    async def _name(page_id, spreadsheet_id=None):
        return "Split Pea"
    cog.get_page_name_by_id = _name
    cog._tab_layout = AsyncMock(return_value=cog.LAYOUT_PLAIN)
    cog._values_get = AsyncMock(return_value={})
    mini = _mini(False)
    mini.url = "http://m"
    assert asyncio.run(cog._ensure_contribution_table(mini, spreadsheet_id="SS")) is None
    kinds = [next(iter(r)) for b in calls for r in b["requests"]]
    assert kinds.index("insertDimension") < kinds.index("addTable")
    insert = next(r["insertDimension"]["range"] for b in calls for r in b["requests"]
                  if "insertDimension" in r)
    assert (insert["startIndex"], insert["endIndex"]) == (0, 4)   # the target band, unchanged
    assert _header_names(calls)[0] == ["key", "Answer", "Length", "Notes"]


# --- rows go in at their place in the list, and nothing is written over -------

LIST = [["a:1", "ARIEL", 5], ["a:2", "BAKER", 5], ["a:3", "CAROL", 5], ["a:4", "DELTA", 5]]


def test_a_new_row_goes_above_the_first_kept_row_that_follows_it_in_the_list():
    assert place_in_order(["a:2", "a:4"], LIST, [LIST[2], LIST[0]]) == [(0, LIST[0]), (2, LIST[2])]
    assert place_in_order(["a:1"], LIST, [LIST[3], LIST[1]]) == [(1, LIST[1]), (2, LIST[3])]
    assert place_in_order([], LIST, [LIST[1], LIST[0]]) == [(0, LIST[0]), (1, LIST[1])]


def test_kept_rows_are_never_moved_even_when_a_solver_has_sorted_them_another_way():
    # DELTA above ARIEL by the solver's own sort; a note row with no key between.
    assert place_in_order(["a:4", "", "a:1"], LIST, [LIST[1]]) == [(0, LIST[1])]
    assert place_in_order(["a:4", "", "a:1"], LIST, [LIST[2]]) == [(0, LIST[2])]


def test_the_planner_reports_the_rows_that_stay_in_order_after_rekeys_and_deletes():
    rows = [(4, ["a:2", "BAKER", "5", "note"]), (5, ["", "", "", "stranded note"]),
            (6, ["a:9", "GONE", "4", ""]), (7, ["a:4", "DELTA", "5", ""])]
    plan = plan_rows(rows, [LIST[1], LIST[3]], header_row=3)
    assert plan.kept_keys == ["a:2", "", "a:4"]
    assert plan.deletes == [6]


def _reconcile_mini(values, desired, table_rows):
    """Reconcile a mini's Table (header at grid row 3, the band A-D) whose
    values read back as *values*; returns the requests sent."""
    cog = _cog()
    cog.get_spreadsheet_id = lambda: "SS"
    cog.sheet_list = AsyncMock(return_value={"sheets": [{
        "properties": {"sheetId": 511, "title": "Split Pea", "index": 0,
                       "gridProperties": {"rowCount": 1000}},
        "tables": [{"tableId": "T1", "name": "Contributions 511",
                    "range": {"sheetId": 511, "startRowIndex": 3, "endRowIndex": 4 + table_rows,
                              "startColumnIndex": 0, "endColumnIndex": 4}}]}]})
    cog._values_get = AsyncMock(return_value={"values": values})
    sent = []

    async def batch(body, spreadsheet_id=None, retry_ambiguous=True):
        sent.append((body["requests"], retry_ambiguous))
    cog.batch_update = batch
    cog.spreadsheet_of = lambda p: "SS"
    assert asyncio.run(cog.render_given_table(_mini(True), desired, skip_unchanged=False)) is True
    return sent


HEAD = [["", "Puzzle Title:"], [], [], ["key", "Answer", "Length", "Notes"]]


def test_an_answer_placed_later_is_inserted_above_the_one_that_follows_it_in_the_list():
    # BAKER is there with a note; a solver has typed under the Table in column B.
    values = HEAD + [["a:2", "BAKER", "5", "anagram?"], ["", "my working"]]
    sent = _reconcile_mini(values, [LIST[0], LIST[1]], table_rows=1)
    reqs, retry = sent[0]
    kinds = [next(iter(r)) for r in reqs]
    ins = next(r["insertRange"] for r in reqs if "insertRange" in r)
    # Room is made at BAKER's row across the Table's full width: BAKER, its note
    # and the solver's cell below all move down one; nothing is written over.
    assert ins == {"range": {"sheetId": "511", "startRowIndex": 4, "endRowIndex": 5,
                             "startColumnIndex": 0, "endColumnIndex": 4},
                   "shiftDimension": "ROWS"}
    writes = [r["updateCells"] for r in reqs if "updateCells" in r]
    new = [w for w in writes if w["rows"][0]["values"][1] == {"userEnteredValue": {"stringValue": "ARIEL"}}]
    assert len(new) == 1
    assert (new[0]["range"]["startRowIndex"], new[0]["range"]["endRowIndex"],
            new[0]["range"]["endColumnIndex"]) == (4, 5, 3)        # Notes is not written
    assert new[0]["rows"][0]["values"][2] == {"userEnteredValue": {"numberValue": 5}}
    # The insert comes before the write into the row it opened.
    assert kinds.index("insertRange") < reqs.index({"updateCells": new[0]})
    # No write lands on the solver's row (grid row 5 before the insert, 6 after).
    assert all(w["range"]["endRowIndex"] <= 6 for w in writes)
    assert not any(w["range"]["startRowIndex"] == 5 and w is not new[0]
                   and w["rows"][0]["values"][1].get("userEnteredValue", {}).get("stringValue") == "ARIEL"
                   for w in writes)
    table = next(r["updateTable"]["table"]["range"] for r in reqs if "updateTable" in r)
    assert (table["startRowIndex"], table["endRowIndex"], table["endColumnIndex"]) == (3, 6, 4)
    assert retry is False       # inserting by row index is not safe to replay


def test_an_answer_that_comes_last_is_inserted_at_the_end_not_written_over_the_cell_below():
    values = HEAD + [["a:1", "ARIEL", "5", ""], ["", "my working"]]
    reqs, _ = _reconcile_mini(values, [LIST[0], LIST[1]], table_rows=1)[0]
    ins = next(r["insertRange"]["range"] for r in reqs if "insertRange" in r)
    assert (ins["startRowIndex"], ins["endRowIndex"]) == (5, 6)     # the solver's row moves down
    assert (ins["startColumnIndex"], ins["endColumnIndex"]) == (0, 4)
    baker = [r["updateCells"] for r in reqs if "updateCells" in r
             and r["updateCells"]["rows"][0]["values"][1] == {"userEnteredValue": {"stringValue": "BAKER"}}]
    assert [w["range"]["startRowIndex"] for w in baker] == [5]


def test_a_removed_answer_takes_its_note_with_it_across_the_table_only():
    values = HEAD + [["a:1", "ARIEL", "5", "note"], ["a:2", "BAKER", "5", ""]]
    reqs, _ = _reconcile_mini(values, [LIST[1]], table_rows=2)[0]
    gone = next(r["deleteRange"] for r in reqs if "deleteRange" in r)
    assert gone["range"] == {"sheetId": "511", "startRowIndex": 4, "endRowIndex": 5,
                             "startColumnIndex": 0, "endColumnIndex": 4}
    assert not any("deleteDimension" in r or "insertRange" in r for r in reqs)


# --- the service -------------------------------------------------------------

class Soup:
    def __init__(self, *, given=True):
        self.hunt = make_hunt()
        self.parent = make_puzzle(id=1, name="Soup Test")
        self.parent.google_page_id = "500"
        self.parent.given_answers = ([
            AnswerData(id=6, answer="baker", position=1, placements=[]),
            AnswerData(id=5, answer="ariel", position=0, placements=[101]),
        ] if given else [])
        self.split_pea = make_puzzle(id=11, name="Split Pea", mini_of=1)
        self.split_pea.google_page_id = "511"
        self.oxtail = make_puzzle(id=12, name="Oxtail", mini_of=1)
        self.oxtail.google_page_id = "512"
        self.minis = [self.split_pea, self.oxtail]
        self.groups = {11: make_round(id=101, target_puzzle_id=11, category_id=None)}
        self.extra = AdditionalSheetData(
            id=77, puzzle_id=1, puzzle_name="Matching", google_page_id="42",
            tab_title="Matching (Soup Test)", given_matching=True)
        self.marked = []

    def db(self):
        by_id = {1: self.parent, 11: self.split_pea, 12: self.oxtail}
        pdb = MagicMock()
        pdb.get_by_attr.side_effect = lambda id: by_id.get(id)
        pdb.get_minis.side_effect = lambda pid: list(self.minis) if pid == 1 else []
        pdb.mark_given_ready.side_effect = lambda pid: self.marked.append(pid)
        gdb = MagicMock()
        gdb.get_given_groups.side_effect = lambda pid: dict(self.groups) if pid == 1 else {}
        sdb = MagicMock()
        sdb.get_given_matching.side_effect = lambda pid: self.extra if pid == 1 else None
        return pdb, gdb, sdb


def _gsheet():
    tab = {"properties": {"sheetId": 42, "title": "Matching (Soup Test)", "index": 5},
           "tables": [{"name": "GivenMinis 42", "tableId": "u"},
                      {"name": "GivenAnswers 42", "tableId": "l"}]}
    g = MagicMock()
    g.spreadsheet_of = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(return_value={"sheets": [tab]})
    g.reconcile_table = AsyncMock(return_value=True)
    g.write_matching_header_rows = AsyncMock()
    g.events = []

    async def ensure(mini):
        # The layout is done under the mini's own lock, before the flag is saved.
        g.events.append(("ensure", mini.id, locks._PUZZLE_LOCKS[mini.id].locked(), mini.given_ready))

    async def render(mini, rows, *, skip_unchanged=True):
        g.events.append(("render", mini.id, mini.given_ready))
        return True
    g.ensure_given_table = AsyncMock(side_effect=ensure)
    g.render_given_table = AsyncMock(side_effect=render)
    return g


async def _refresh(soup, g, **kw):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    svc = PuzzleService(bot)
    svc.refresh_header_links = AsyncMock(return_value=[])
    pdb, gdb, sdb = soup.db()
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        problems = await svc.refresh_given_matching_tab(soup.hunt, soup.parent, **kw)
    return problems, svc


def _renders(g):
    return [(c.args[0].id, c.args[1], c.kwargs) for c in g.render_given_table.await_args_list]


async def test_minis_first_the_first_refresh_lays_each_mini_out_under_its_lock_then_fills_it():
    soup = Soup()
    g = _gsheet()
    problems, svc = await _refresh(soup, g)
    assert problems == []
    # Laid out under the mini's lock while still not ready; rows written once ready.
    assert g.events == [("ensure", 11, True, False), ("render", 11, True),
                        ("ensure", 12, True, False), ("render", 12, True)]
    assert _renders(g) == [(11, [["a:5", "ARIEL", 5]], {"skip_unchanged": True}),
                           (12, [], {"skip_unchanged": True})]
    assert soup.marked == [11, 12]
    # The Feeds line the layout cleared is written back, per mini, after the flag.
    assert [c.args[1][0].id for c in svc.refresh_header_links.await_args_list] == [11, 12]
    assert all(c.args[1][0].given_ready for c in svc.refresh_header_links.await_args_list)
    assert not locks._PUZZLE_LOCKS[11].locked() and not locks._PUZZLE_LOCKS[12].locked()


async def test_a_layout_that_fails_saves_no_flag_and_the_other_mini_is_still_done():
    soup = Soup()
    g = _gsheet()
    g.ensure_given_table = AsyncMock(side_effect=[RuntimeError("Sheets 500"), None])
    problems, svc = await _refresh(soup, g)
    assert problems == ["The table on Split Pea's own tab could not be updated. Try the rebuild again."]
    assert soup.marked == [12]
    assert soup.split_pea.given_ready is False
    assert [r[0] for r in _renders(g)] == [12]
    assert [c.args[1][0].id for c in svc.refresh_header_links.await_args_list] == [12]


async def test_rows_that_fail_after_the_layout_leave_the_flag_saved():
    # The header has moved by then: the flag must say so whatever happens next.
    soup = Soup()
    g = _gsheet()
    g.render_given_table = AsyncMock(side_effect=[RuntimeError("Sheets 429"), True])
    problems, svc = await _refresh(soup, g)
    assert problems == ["The table on Split Pea's own tab could not be updated. Try the rebuild again."]
    assert soup.marked == [11, 12]
    assert [c.args[1][0].id for c in svc.refresh_header_links.await_args_list] == [11, 12]


async def test_the_minis_are_done_when_the_matching_tab_has_lost_its_tables():
    soup = Soup()
    soup.split_pea.given_ready = soup.oxtail.given_ready = True
    g = _gsheet()
    g.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 42, "title": "Matching (Soup Test)", "index": 5}, "tables": []}]})
    g._values_get = AsyncMock(return_value={"values": [["a solver's cells"]]})
    problems, _ = await _refresh(soup, g)
    assert problems == ["The matching tab has lost its tables, so nothing on it was updated. To start it again, delete the tab and it will be made again (notes typed on it are lost)."]
    assert [r[0] for r in _renders(g)] == [11, 12]


async def test_the_minis_are_done_when_the_matching_tab_raises_and_the_error_still_surfaces():
    soup = Soup()
    soup.split_pea.given_ready = soup.oxtail.given_ready = True
    g = _gsheet()
    g.reconcile_table = AsyncMock(side_effect=RuntimeError("Sheets 500"))
    with pytest.raises(RuntimeError, match="Sheets 500"):
        await _refresh(soup, g)
    assert [r[0] for r in _renders(g)] == [11, 12]


async def test_ready_minis_are_emptied_even_when_the_matching_tabs_record_is_gone():
    soup = Soup(given=False)
    soup.extra = None
    soup.split_pea.given_ready = True
    g = _gsheet()
    problems, _ = await _refresh(soup, g)
    assert problems == []
    g.sheet_list.assert_not_awaited()          # nothing to do for the matching tab
    assert _renders(g) == [(11, [], {"skip_unchanged": True})]


async def test_a_puzzle_with_minis_and_no_given_answers_makes_no_sheets_call_at_all():
    soup = Soup(given=False)
    soup.extra = None
    g = _gsheet()
    problems, _ = await _refresh(soup, g)
    assert problems == []
    g.sheet_list.assert_not_awaited()
    assert g.events == [] and soup.marked == []


async def test_a_ready_mini_is_kept_in_step_without_being_saved_again():
    soup = Soup()
    soup.split_pea.given_ready = soup.oxtail.given_ready = True
    g = _gsheet()
    problems, svc = await _refresh(soup, g)
    assert problems == []
    assert _renders(g) == [(11, [["a:5", "ARIEL", 5]], {"skip_unchanged": True}),
                           (12, [], {"skip_unchanged": True})]
    assert g.events == [("render", 11, True), ("render", 12, True)]   # no second layout
    assert soup.marked == []
    svc.refresh_header_links.assert_not_awaited()


async def test_with_no_given_answers_left_a_ready_minis_table_empties_and_a_plain_mini_is_left_alone():
    soup = Soup(given=False)
    soup.split_pea.given_ready = True
    g = _gsheet()
    problems, _ = await _refresh(soup, g)
    assert problems == []
    assert _renders(g) == [(11, [], {"skip_unchanged": True})]
    assert soup.marked == []


async def test_a_mini_with_no_tab_is_skipped_and_a_lost_table_is_a_line():
    soup = Soup()
    soup.split_pea.google_page_id = ""
    soup.oxtail.given_ready = True
    g = _gsheet()
    g.render_given_table = AsyncMock(return_value=False)
    problems, _ = await _refresh(soup, g)
    assert [r[0] for r in _renders(g)] == [12]
    assert problems == ["The table on Oxtail's own tab was not found, so it wasn't updated."]


async def test_a_rebuild_rewrites_the_minis_tables_whether_or_not_they_changed():
    soup = Soup()
    soup.split_pea.given_ready = soup.oxtail.given_ready = True
    g = _gsheet()
    await _refresh(soup, g, rewrite_header_rows=True)
    assert [r[2] for r in _renders(g)] == [{"skip_unchanged": False}] * 2


async def test_a_mini_deleted_before_its_turn_is_not_laid_out():
    soup = Soup()
    g = _gsheet()
    pdb, gdb, sdb = soup.db()
    by_id = {1: soup.parent, 12: soup.oxtail}      # Split Pea is gone by the re-read
    pdb.get_by_attr.side_effect = lambda id: by_id.get(id)
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    svc = PuzzleService(bot)
    svc.refresh_header_links = AsyncMock(return_value=[])
    with patch("bot.core.puzzle_service.PuzzleJsonDb", pdb), \
            patch("bot.core.puzzle_service.TagGroupJsonDb", gdb), \
            patch("bot.core.puzzle_service.SheetsJsonDb", sdb):
        problems = await svc.refresh_given_matching_tab(soup.hunt, soup.parent)
    assert problems == []
    assert [e[:2] for e in g.events] == [("ensure", 12), ("render", 12)]


# --- a mini made while its parent has given answers ---------------------------

async def _create_mini(parent_given):
    from bot.core.puzzle_service import PuzzleService
    gsheet = MagicMock()
    gsheet.compute_insert_index = AsyncMock(return_value=0)
    gsheet.mini_insert_index = AsyncMock(return_value=0)
    seen = []

    async def _create(mini, **kw):
        seen.append(mini.given_ready)
        mini.google_page_id = "555"
    gsheet.create_puzzle_spreadsheet = AsyncMock(side_effect=_create)
    bot = MagicMock()
    bot.get_cog.return_value = gsheet
    svc = PuzzleService(bot)
    svc._mark_has_minis = AsyncMock()
    svc._links_to_safe = MagicMock(return_value=[])
    svc.refresh_parent_rollup = AsyncMock()
    svc.refresh_header_links = AsyncMock()
    parent = make_puzzle(id=1, name="Soup Test")
    parent.given_answers = parent_given
    thread = MagicMock(id=5)
    thread.name = "t"
    thread.send = AsyncMock()
    channel = MagicMock()
    channel.create_thread = AsyncMock(return_value=thread)
    guild = MagicMock()
    guild.get_channel.return_value = channel
    with patch("bot.core.puzzle_service.PuzzleJsonDb") as pdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as tgdb:
        tgdb.get_by_attr.return_value.expected_feeding_answers = None
        pdb.get_all_from_hunt.return_value = []
        pdb.commit.side_effect = lambda p: setattr(p, "id", 2)
        mini = await svc.create_mini(guild, make_hunt(), parent, "Oxtail")
        seen.append([c.args for c in pdb.mark_given_ready.call_args_list])
    return mini, seen


async def test_a_mini_made_while_its_parent_has_given_answers_is_ready_before_its_tab_is_made():
    mini, seen = await _create_mini([AnswerData(id=5, answer="ariel", position=0)])
    # Ready before its tab is made, and stored by the flag's own writer (commit skips it).
    assert seen == [True, [(2,)]]
    assert mini.given_ready is True


async def test_a_mini_of_a_puzzle_with_no_given_answers_is_made_plain():
    for none_yet in ([], None):
        mini, seen = await _create_mini(none_yet)
        assert seen == [False, []]
        assert mini.given_ready is False


def test_given_ready_is_a_stored_column_that_defaults_off():
    assert PuzzleData().given_ready is False
