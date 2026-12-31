"""An explicit rebuild repairs a Meta Matching tab whose Table is really gone
(decision 2026-11-30, follow-up to review 2026-11-29 M2).

`!rebuild_matching` and the reconcile apply set the damaged tab aside as
"<title> (old)", build a fresh tab and carry the solvers' notes across with the
Unassigned cut-over's note writer. The background refresh never renames a tab.

Sheets is a small stateful fake here, so a second run sees what the first one
left behind (the retry cases).
"""
import copy
import re
from unittest.mock import AsyncMock, MagicMock, call, patch

from googleapiclient.errors import HttpError

from bot.cogs.puzzles import Puzzles
from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core import matching
from tests.conftest import make_cog, make_ctx, make_hunt


# -- pure helpers ---------------------------------------------------------

def test_matching_tab_notes_reads_feeder_and_meta_notes_by_key():
    values = [
        ["", "Answers still needed:"],
        ["key", "Meta", "Answer", "Assigned", "Unsolved", "Expected", "Need", "Notes"],
        ["m:3", "Big", "", "", "", "", "", "meta note"],
        ["m:4", "Small", "", "", "", "", "", "  "],
        ["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"],
        ["a:5:50", "Five", "CAT", "3", "", "first"],
        ["a:5:51", "Five", "DOG", "3", "", "second"],
        ["a:5:52", "Five", "EMU", "3", "", "first"],   # a repeat is not doubled
        ["p:6", "Six", "", "", "", "placeholder"],
        ["a:7:70", "Seven", "EEL", "3", ""],
        ["junk", "", "", "", "", "stray"],
    ]
    assert matching.matching_tab_notes(values) == {
        "feeders": {5: "first\nsecond", 6: "placeholder"},
        "metas": {3: "meta note"},
    }
    assert matching.matching_tab_notes(None) == {"feeders": {}, "metas": {}}


def test_matching_tab_notes_finds_notes_after_a_target_of_column():
    """A tab made with the "Target of" column (ruling 1c, 2026-12-11) has its Feeders
    notes one column further right; the Feeders header row says which layout it is."""
    values = [
        ["key", "Meta", "Answer", "Assigned", "Unsolved", "Expected", "Need", "Notes"],
        ["m:3", "Big", "", "", "", "", "", "meta note"],
        ["key", "Puzzle", "Answer", "Length", "Assigned to", "Target of", "Notes"],
        ["a:5:50", "Five", "CAT", "3", "", "", "a note"],
        ["a:9:90", "Nine", "OWL", "3", "", "Big", "target note"],
        ["p:6", "Six", "", "", "", "Small"],                 # a Target of value is not a note
    ]
    assert matching.matching_tab_notes(values) == {
        "feeders": {5: "a note", 9: "target note"},
        "metas": {3: "meta note"},
    }


def test_notes_index_finds_the_notes_column_by_name():
    assert matching.notes_index(["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"], 5) == 5
    assert matching.notes_index(
        ["key", "Puzzle", "Answer", "Length", "Assigned to", "Target of", "Notes"], 5) == 6
    # No header to go by (a key column only, or a renamed heading): the given position.
    assert matching.notes_index(["key"], 5) == 5
    assert matching.notes_index([], 7) == 7
    # A solver's own "Notes" further right is not the bot's column.
    assert matching.notes_index(["key", "P", "A", "L", "Assigned to", "x", "y", "Notes"], 5) == 5


async def test_cutover_notes_land_in_notes_on_a_tab_with_a_target_of_column():
    """_cutover_write_notes found Notes by position (column F); on a tab with the
    "Target of" column that is the bot's own column, and Notes is G."""
    from bot.core.puzzle_service import PuzzleService
    g = MagicMock()
    g.get_spreadsheet_id = MagicMock(return_value="SS")
    g.sheet_list = AsyncMock(return_value={"sheets": [{
        "properties": {"sheetId": 42, "title": "Meta Matching"},
        "tables": [{"tableId": "8", "name": "MatchingFeeders", "range": {
            "sheetId": 42, "startRowIndex": 6, "endRowIndex": 9,
            "startColumnIndex": 0, "endColumnIndex": 7}}]}]})
    g._values_get = AsyncMock(return_value={"values": [
        ["key", "Puzzle", "Answer", "Length", "Assigned to", "Target of", "Notes"],
        ["a:5:50", "Five", "CAT", "3", "", "Big"],
        ["p:6", "Six", "", "", "", "", "already here"],
    ]})
    g.batch_update = AsyncMock()
    hunt = make_hunt(matching_sheet_page_id=42)
    ok = await PuzzleService(MagicMock())._cutover_write_notes(g, hunt, {5: "five note", 6: "six note"})
    assert ok is True
    reqs = g.batch_update.await_args.args[0]["requests"]
    assert [(r["updateCells"]["range"]["startRowIndex"], r["updateCells"]["range"]["startColumnIndex"])
            for r in reqs] == [(7, 6)]       # puzzle 5's row, column G; puzzle 6 keeps its note
    assert reqs[0]["updateCells"]["rows"][0]["values"][0] == {"userEnteredValue": {"stringValue": "five note"}}


def test_first_row_by_meta_picks_meta_keys_only():
    keys = ["key", "m:3", "a:5:50", "m:4", "m:3"]
    assert matching.first_row_by_meta(keys) == {3: 1, 4: 3}


# -- a stateful Sheets fake -----------------------------------------------

# The damaged tab: its Feeders Table was deleted (or converted to a plain
# range), so the cells are still there but no Table carries the name or id.
OLD_GRID = [
    ["", "Answers still needed:", "1"],
    ["tip"],
    [],
    ["key", "Meta", "Answer", "Assigned", "Unsolved", "Expected", "Need", "Notes"],
    ["m:3", "Big Meta", "", "1", "", "4", "3", "meta note"],
    [],
    ["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"],
    ["a:5:50", "Five", "CAT", "3", "", "feeder note"],
    ["a:5:51", "Five", "DOG", "3", "", "second answer note"],
    ["p:6", "Six", "", "", "", "placeholder note"],
    ["a:7:70", "Seven", "EEL", "3", ""],
]

# What a fresh tab holds once its Tables exist and are reconciled.
NEW_GRID = [
    ["", "Answers still needed:"],
    ["tip"],
    [],
    ["key", "Meta", "Answer", "Assigned", "Unsolved", "Expected", "Need", "Notes"],
    ["m:3", "Big Meta"],
    [],
    ["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"],
    ["a:5:50", "Five", "CAT", "3", ""],
    ["a:5:51", "Five", "DOG", "3", ""],
    ["p:6", "Six"],
    ["a:7:70", "Seven", "EEL", "3", ""],
]


def _metas_table(tid="501"):
    return {"tableId": tid, "name": "MatchingMetas", "range": {
        "sheetId": 0, "startRowIndex": 3, "endRowIndex": 5,
        "startColumnIndex": 0, "endColumnIndex": 8}}


def _feeders_table(tid="502", name="MatchingFeeders"):
    return {"tableId": tid, "name": name, "range": {
        "sheetId": 0, "startRowIndex": 6, "endRowIndex": 11,
        "startColumnIndex": 0, "endColumnIndex": 6}}


def _internal_error():
    """What Sheets answers an addTable whose name is taken (seen live 2026-11-30)."""
    return HttpError(MagicMock(status=500), b'{"error": {"message": "Internal error encountered."}}')


class FakeSheets:
    """Tabs keyed by page id: {"title", "tables", "values"}.

    Like Sheets, Table names are unique across the WHOLE spreadsheet, not per
    tab, and a batch is atomic: a request that fails leaves nothing applied.
    """

    def __init__(self, tabs):
        self.tabs = tabs
        self.requests = []
        self.rename_error = None
        self.create_errors = []
        self.next_page_id = 77
        g = MagicMock()
        g.get_spreadsheet_id = MagicMock(return_value="SS")
        g._sheet_props_request = GoogleSheets._sheet_props_request
        g.sheet_list = AsyncMock(side_effect=self.sheet_list)
        g.get_page_name_by_id = AsyncMock(side_effect=self.get_page_name_by_id)
        g.get_page_id_by_name = AsyncMock(side_effect=self.get_page_id_by_name)
        g.create_blank_tab = AsyncMock(side_effect=self.create_blank_tab)
        g.ensure_matching_tab = AsyncMock(side_effect=self.ensure_matching_tab)
        g.write_matching_header_rows = AsyncMock()
        g.batch_update = AsyncMock(side_effect=self.batch_update)
        g._values_get = AsyncMock(side_effect=self.values_get)
        g.reconcile_table = AsyncMock(side_effect=self.reconcile_table)
        self.g = g

    def titles(self):
        return {pid: t["title"] for pid, t in self.tabs.items()}

    async def sheet_list(self, spreadsheet_id=None):
        return {"sheets": [{"properties": {"sheetId": pid, "title": t["title"]},
                            "tables": copy.deepcopy(t["tables"])}
                           for pid, t in self.tabs.items()]}

    async def get_page_name_by_id(self, page_id, spreadsheet_id=None):
        tab = self.tabs.get(page_id)
        return tab["title"] if tab else None

    async def get_page_id_by_name(self, name, spreadsheet_id=None):
        return next((pid for pid, t in self.tabs.items() if t["title"] == name), None)

    async def create_blank_tab(self, spreadsheet_id, name):
        if self.create_errors:
            raise self.create_errors.pop(0)
        if name in self.titles().values():
            raise RuntimeError("duplicate tab name")
        pid = self.next_page_id
        self.next_page_id += 1
        self.tabs[pid] = {"title": name, "tables": [], "values": []}
        return pid

    def table_names(self):
        return [t["name"] for tab in self.tabs.values() for t in tab["tables"]]

    def _add_table(self, page_id, table):
        if table["name"] in self.table_names():
            raise _internal_error()
        self.tabs[page_id]["tables"].append(table)

    async def ensure_matching_tab(self, page_id, spreadsheet_id=None):
        # One batch, as the real method sends: both addTables or neither.
        saved = copy.deepcopy(self.tabs)
        try:
            self._add_table(page_id, _metas_table("601"))
            self._add_table(page_id, _feeders_table("602"))
        except Exception:
            self.tabs = saved
            raise
        self.tabs[page_id]["values"] = copy.deepcopy(NEW_GRID)
        return 601, 602

    async def batch_update(self, body, spreadsheet_id=None):
        saved = copy.deepcopy(self.tabs)
        try:
            return self._apply(body)
        except Exception:
            self.tabs = saved
            raise

    def _apply(self, body):
        for req in body["requests"]:
            props = req.get("updateSheetProperties", {}).get("properties", {})
            if "title" in props:
                if self.rename_error is not None:
                    raise self.rename_error
                self.tabs[props["sheetId"]]["title"] = props["title"]
            upd = req.get("updateTable")
            if upd:
                if upd["table"]["name"] in self.table_names():
                    raise _internal_error()
                for tab in self.tabs.values():
                    for t in tab["tables"]:
                        if t["tableId"] == upd["table"]["tableId"]:
                            t["name"] = upd["table"]["name"]
            self.requests.append(req)
        return {"replies": []}

    async def values_get(self, spreadsheet_id, rng):
        m = re.fullmatch(r"'(.*)'!A(\d*):[A-Z](\d*)", rng)
        assert m, rng
        title = m.group(1).replace("''", "'")
        pid = next(pid for pid, t in self.tabs.items() if t["title"] == title)
        grid = self.tabs[pid]["values"]
        if m.group(2):
            grid = grid[int(m.group(2)) - 1:int(m.group(3))]
        return {"values": copy.deepcopy(grid)}

    async def reconcile_table(self, **kw):
        tab = next(sh for sh in kw["sheet_snapshot"]
                   if sh["properties"]["sheetId"] == kw["page_id"])
        return any(t["name"] == kw["table_name"] for t in tab.get("tables", []))

    def notes_written(self):
        """{(page id, row, col): text} of every Notes cell written."""
        out = {}
        for req in self.requests:
            cells = req.get("updateCells")
            if cells:
                r = cells["range"]
                out[(r["sheetId"], r["startRowIndex"], r["startColumnIndex"])] = (
                    cells["rows"][0]["values"][0]["userEnteredValue"]["stringValue"])
        return out


def _damaged(extra_tabs=None):
    """Tab 42 "Meta Matching" with its Feeders Table gone; ids stored as 42/501/502."""
    tabs = {42: {"title": "Meta Matching", "tables": [_metas_table("501")],
                 "values": copy.deepcopy(OLD_GRID)}}
    tabs.update(extra_tabs or {})
    return FakeSheets(tabs)


class _Store:
    """The hunt row's three matching ids, as HuntJsonDb would hold them."""

    def __init__(self, ids=(42, 501, 502)):
        self.ids = ids
        self.set_error = None
        self.hdb = MagicMock()
        self.hdb.get_by_attr.side_effect = lambda **kw: self.hunt()
        self.hdb.set_matching_ids.side_effect = self.set_ids

    def hunt(self):
        page, metas, feeders = self.ids
        return make_hunt(id=1, google_sheet_id="SS", matching_sheet_page_id=page,
                         matching_metas_table_id=metas, matching_feeders_table_id=feeders,
                         unassigned_sheet_page_id=None)

    def set_ids(self, hunt_id, page, metas, feeders):
        if self.set_error is not None:
            err, self.set_error = self.set_error, None
            raise err
        self.ids = (page, metas, feeders)


def _svc(fake):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = fake.g
    return PuzzleService(bot, notifier=AsyncMock())


def _patched(store):
    """The DAOs refresh_matching_tab reads, patched at the service import site."""
    hdb = patch("bot.core.puzzle_service.HuntJsonDb", store.hdb)
    groups = patch("bot.core.puzzle_service.TagGroupJsonDb")
    puzzles = patch("bot.core.puzzle_service.PuzzleJsonDb")
    return hdb, groups, puzzles


def _unclaimed():
    """No puzzle or additional sheet owns any tab, so a leftover tab is adopted."""
    return patch("bot.core.puzzle_service.SheetsJsonDb", **{"get_by_page_id.return_value": []})


async def _rebuild(fake, store):
    """Run !rebuild_matching against the fake; return the reply."""
    hdb, groups, puzzles = _patched(store)
    with hdb, groups as g, puzzles as p, _unclaimed():
        g.get_all.return_value = []
        p.get_all_from_hunt.return_value = []
        p.get_by_attr.return_value = None
        cog = make_cog(hunt=store.hunt())
        cog.service = _svc(fake)
        ctx = make_ctx()
        await Puzzles.rebuild_matching.callback(cog, ctx)
        return ctx.send.await_args.args[0]


EXPECTED_NOTES = {
    (77, 7, 5): "feeder note\nsecond answer note",   # puzzle 5's first Feeders row
    (77, 9, 5): "placeholder note",                  # puzzle 6
    (77, 4, 7): "meta note",                         # meta 3's Metas row, column H
}


# -- !rebuild_matching ----------------------------------------------------

async def test_rebuild_matching_sets_a_damaged_tab_aside_and_builds_a_fresh_one():
    fake, store = _damaged(), _Store()
    reply = await _rebuild(fake, store)

    assert fake.titles() == {42: "Meta Matching (old)", 77: "Meta Matching"}
    # The set-aside Table gave up its name, so the fresh tab could take it.
    assert [t["name"] for t in fake.tabs[42]["tables"]] == ["MatchingMetasOld"]
    assert [t["name"] for t in fake.tabs[77]["tables"]] == ["MatchingMetas", "MatchingFeeders"]
    # Ids cleared first, then the new tab's saved.
    assert store.hdb.set_matching_ids.call_args_list == [
        call(1, None, None, None), call(1, 77, 601, 602)]
    assert fake.notes_written() == EXPECTED_NOTES
    assert fake.g.create_blank_tab.await_count == 1
    assert reply.startswith(":wrench:")
    assert "MatchingFeeders" in reply and "`Meta Matching (old)`" in reply
    assert "notes were carried over" in reply
    assert ":warning:" not in reply


async def test_rebuild_matching_uses_the_next_free_old_title():
    fake = _damaged({50: {"title": "Meta Matching (old)", "tables": [], "values": []}})
    reply = await _rebuild(fake, _Store())
    assert fake.titles() == {42: "Meta Matching (old 2)", 50: "Meta Matching (old)",
                             77: "Meta Matching"}
    assert "`Meta Matching (old 2)`" in reply
    # Carried from the tab just set aside, not the older one.
    assert fake.notes_written() == EXPECTED_NOTES


async def test_the_set_aside_table_takes_the_next_free_old_name():
    # An earlier repair already holds "MatchingMetasOld".
    fake = _damaged({50: {"title": "Meta Matching (old)",
                          "tables": [dict(_metas_table("401"), name="MatchingMetasOld")],
                          "values": []}})
    store = _Store()
    reply = await _rebuild(fake, store)
    assert [t["name"] for t in fake.tabs[42]["tables"]] == ["MatchingMetasOld2"]
    assert [t["name"] for t in fake.tabs[50]["tables"]] == ["MatchingMetasOld"]
    assert store.ids == (77, 601, 602)
    assert fake.notes_written() == EXPECTED_NOTES
    assert ":warning:" not in reply


async def test_a_rebuild_recovers_an_empty_tab_left_by_a_table_name_clash():
    # What the test hunt was left with on 2026-11-30: the tab was set aside
    # with its MatchingMetas Table still named so, the ids were cleared, a
    # fresh empty "Meta Matching" tab was made, and its addTable then clashed.
    fake = FakeSheets({
        42: {"title": "Meta Matching (old)", "tables": [_metas_table("501")],
             "values": copy.deepcopy(OLD_GRID)},
        77: {"title": "Meta Matching", "tables": [], "values": []}})
    fake.next_page_id = 78
    store = _Store((None, None, None))

    reply = await _rebuild(fake, store)

    # The empty tab is adopted by name: no third tab.
    assert fake.titles() == {42: "Meta Matching (old)", 77: "Meta Matching"}
    assert [t["name"] for t in fake.tabs[42]["tables"]] == ["MatchingMetasOld"]
    assert [t["name"] for t in fake.tabs[77]["tables"]] == ["MatchingMetas", "MatchingFeeders"]
    assert store.ids == (77, 601, 602)
    fake.g.ensure_matching_tab.assert_awaited_once_with(77)   # writes rows 1-2 too
    assert fake.notes_written() == EXPECTED_NOTES
    assert "`Meta Matching (old)`" in reply and "carried" in reply
    assert ":warning:" not in reply


async def test_a_renamed_table_still_heals_in_place_with_no_cutover():
    fake = FakeSheets({42: {"title": "Meta Matching",
                            "tables": [_metas_table("501"),
                                       _feeders_table("502", name="Our feeders")],
                            "values": copy.deepcopy(OLD_GRID)}})
    store = _Store()
    reply = await _rebuild(fake, store)
    assert fake.titles() == {42: "Meta Matching"}
    fake.g.create_blank_tab.assert_not_awaited()
    store.hdb.set_matching_ids.assert_not_called()
    assert fake.notes_written() == {}
    assert reply == ":white_check_mark: Meta Matching tab reconciled."


async def test_a_failed_rename_changes_nothing_and_is_reported():
    fake, store = _damaged(), _Store()
    fake.rename_error = RuntimeError("quota")
    reply = await _rebuild(fake, store)
    assert fake.titles() == {42: "Meta Matching"}
    store.hdb.set_matching_ids.assert_not_called()
    fake.g.create_blank_tab.assert_not_awaited()
    assert reply.startswith(":warning:")
    assert "could not be renamed" in reply and "MatchingFeeders" in reply


async def test_a_retry_after_the_rename_alone_carries_the_notes_into_one_new_tab():
    # The first rebuild renamed the tab and cleared the ids, then failed
    # before the fresh tab existed.
    fake, store = _damaged(), _Store()
    fake.create_errors = [RuntimeError("quota")]
    first = await _rebuild(fake, store)
    assert first.startswith(":warning:")
    assert fake.titles() == {42: "Meta Matching (old)"}
    assert store.ids == (None, None, None)
    # The Table gave up its name with the tab rename, so no clash is left behind.
    assert [t["name"] for t in fake.tabs[42]["tables"]] == ["MatchingMetasOld"]

    # The retry finds no Meta Matching tab and an "(old)" one.
    reply = await _rebuild(fake, store)
    assert fake.titles() == {42: "Meta Matching (old)", 77: "Meta Matching"}
    assert store.ids == (77, 601, 602)
    assert fake.notes_written() == EXPECTED_NOTES
    assert "`Meta Matching (old)`" in reply and "carried" in reply


async def test_a_retry_after_the_rename_but_before_the_ids_cleared_does_not_rename_again():
    fake, store = _damaged(), _Store()
    store.set_error = RuntimeError("db gone")
    first = await _rebuild(fake, store)
    assert first.startswith(":warning:")
    assert fake.titles() == {42: "Meta Matching (old)"}
    assert store.ids == (42, 501, 502)      # still pointing at the renamed tab

    reply = await _rebuild(fake, store)
    assert fake.titles() == {42: "Meta Matching (old)", 77: "Meta Matching"}
    assert store.ids == (77, 601, 602)
    assert fake.notes_written() == EXPECTED_NOTES
    assert "`Meta Matching (old)`" in reply


async def test_a_healthy_tab_with_an_old_one_beside_it_carries_nothing():
    # After a repair, later rebuilds leave the "(old)" tab and the notes alone.
    fake = FakeSheets({
        42: {"title": "Meta Matching (old)", "tables": [_metas_table("501")],
             "values": copy.deepcopy(OLD_GRID)},
        77: {"title": "Meta Matching", "tables": [_metas_table("601"), _feeders_table("602")],
             "values": copy.deepcopy(NEW_GRID)}})
    store = _Store((77, 601, 602))
    reply = await _rebuild(fake, store)
    assert fake.notes_written() == {}
    store.hdb.set_matching_ids.assert_not_called()
    assert reply == ":white_check_mark: Meta Matching tab reconciled."


# -- the background refresh only reports ----------------------------------

async def test_the_background_refresh_renames_nothing():
    fake, store = _damaged(), _Store()
    hdb, groups, puzzles = _patched(store)
    with hdb, groups as g, puzzles as p, \
            patch("bot.core.puzzle_service.logger") as log:
        g.get_all.return_value = []
        p.get_all_from_hunt.return_value = []
        await _svc(fake).refresh_matching_tab_safe(store.hunt())
    assert fake.titles() == {42: "Meta Matching"}
    store.hdb.set_matching_ids.assert_not_called()
    fake.g.create_blank_tab.assert_not_awaited()
    assert fake.notes_written() == {}
    assert "MatchingFeeders" in str(log.error.call_args)


# -- the reconcile apply does the same ------------------------------------

async def test_reconcile_apply_repairs_the_tab_and_says_so():
    fake, store = _damaged(), _Store()
    svc = _svc(fake)
    hdb, groups, puzzles = _patched(store)
    guild = MagicMock()
    guild.categories = []
    with hdb, groups as g, puzzles as p, \
            patch.object(svc, "_fetch_present_tab_ids", new=AsyncMock(return_value={})), \
            patch.object(svc, "refresh_targets", new=AsyncMock(return_value=[])), \
            patch.object(svc, "refresh_header_links", new=AsyncMock(return_value=[])), \
            patch.object(svc, "_collect_orphan_tabs", new=AsyncMock()):
        g.get_all.return_value = []
        p.get_all_from_hunt.return_value = []
        report = await svc.reconcile(guild, store.hunt(), apply=True)

    assert fake.titles() == {42: "Meta Matching (old)", 77: "Meta Matching"}
    assert fake.notes_written() == EXPECTED_NOTES
    assert report.failures == []
    rebuilt = [a for a in report.actions if a.kind == "matching_tab_rebuilt"]
    assert len(rebuilt) == 1
    assert "`Meta Matching (old)`" in rebuilt[0].detail
    assert "notes were carried over" in rebuilt[0].detail
    text = Puzzles._format_reconcile_report(report, applied=True)
    assert rebuilt[0].detail in text


# -- the set-aside tab is never offered for deletion ----------------------

async def test_orphan_scan_skips_old_matching_tabs():
    fake = FakeSheets({
        50: {"title": "Meta Matching (old)", "tables": [], "values": []},
        51: {"title": "Meta Matching (old 2)", "tables": [], "values": []},
        52: {"title": "Stray", "tables": [], "values": []}})
    report = MagicMock()
    hunt = make_hunt(id=1, google_sheet_id="SS", matching_sheet_page_id=None, unassigned_sheet_page_id=None,
                     evidence_sheet_page_id=None)
    with patch("bot.core.puzzle_service.SheetsJsonDb") as S, \
            patch("bot.core.puzzle_service.PuzzleJsonDb") as P:
        S.get_by_hunt.return_value = P.get_all_from_hunt.return_value = []
        await _svc(fake)._collect_orphan_tabs(hunt, report, {"50", "51", "52"})
    report.add_orphan_tab.assert_called_once_with(52, "Stray")

