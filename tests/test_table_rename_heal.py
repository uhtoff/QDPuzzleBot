"""A bot Table a solver renamed is adopted and renamed back (PLANS: "Survive a
renamed roll-up Table").

The bot finds its Tables by name. When the name misses, a Table is adopted only
when BOTH hold: it is anchored where the bot puts that kind of Table (column A,
at an expected header row) AND its header row starts with the names the bot
writes for that kind. Solver columns after the bot's are fine. Two Tables that
both pass: neither is adopted.

Sheets is mocked: a fake grid answers the header reads, and batch_update only
records. Whether Sheets accepts the updateTable is not tested here.
"""
import asyncio
import re
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core.sheet_tables import (
    AmbiguousTables, EVIDENCE_TABLE_NAME, UnrecognisedTable, anchored_tables, contribution_table_name,
    header_matches,
)
from tests.conftest import make_hunt, make_puzzle

P = 900
OURS = contribution_table_name(P)
LEGACY = ["key", "Source", "Type", "Content"]
IMAGE = LEGACY + ["Image"]
GIVEN = ["key", "Answer", "Length", "Notes"]
EVIDENCE = ["id", "Source Puzzle", "Note", "Target Puzzle", "Logged At"]


def _table(tid, name, row, col, cells):
    """A Table whose header row holds `cells`, anchored at (row, col), 0-based."""
    return {"tableId": tid, "name": name,
            "range": {"sheetId": P, "startRowIndex": row, "endRowIndex": row + 1,
                      "startColumnIndex": col, "endColumnIndex": col + len(cells)},
            "_cells": cells}


def _col(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _cog(tables, title="Alpha", extra_rows=None):
    """A cog over one tab (page P) holding `tables`. _values_get answers from a
    grid built from each Table's header cells (plus `extra_rows`: {row: cells
    from column A})."""
    grid = {}
    for row, cells in (extra_rows or {}).items():
        for i, c in enumerate(cells):
            grid[(row, i)] = c
    for t in tables:
        rng = t["range"]
        for i, c in enumerate(t["_cells"]):
            grid[(rng["startRowIndex"], rng["startColumnIndex"] + i)] = c
    cog = GoogleSheets.__new__(GoogleSheets)
    cog.get_spreadsheet_id = lambda: "SS"
    cog.spreadsheet_of = lambda p: "SS"
    cog.get_page_name_by_id = AsyncMock(return_value=title)
    cog._tab_layout = AsyncMock(return_value=GoogleSheets.LAYOUT_TARGET)
    cog._add_contribution_table = AsyncMock()
    cog._promote_compact = AsyncMock()
    cog.promote_tab_to_target = AsyncMock()
    cog.sheet_list = AsyncMock(return_value={"sheets": [{
        "properties": {"sheetId": P, "title": title,
                       "gridProperties": {"rowCount": 1000}},
        "tables": tables}]})
    reads = []

    async def values_get(spreadsheet_id, a1_range):
        reads.append(a1_range)
        m = re.fullmatch(r"'[^']*'!([A-Z]+)(\d*):([A-Z]+)(\d*)", a1_range)
        assert m, a1_range
        c0, c1 = _col(m.group(1)), _col(m.group(3))
        last = max([r for r, _ in grid] or [0])
        r0 = int(m.group(2)) - 1 if m.group(2) else 0
        r1 = int(m.group(4)) - 1 if m.group(4) else last
        out = []
        for r in range(r0, r1 + 1):
            row = [grid.get((r, c), "") for c in range(c0, c1 + 1)]
            while row and row[-1] == "":
                row.pop()                  # Sheets drops trailing empty cells
            out.append(row)
        while out and not out[-1]:
            out.pop()                      # ... and trailing empty rows
        return {"values": out} if out else {}

    cog._values_get = values_get
    cog.batch_update = AsyncMock(return_value={"replies": []})
    cog._reads = reads
    return cog


def _requests(cog):
    return [r for c in cog.batch_update.await_args_list for r in c.args[0]["requests"]]


def _rename(tid, name):
    return {"updateTable": {"table": {"tableId": tid, "name": name}, "fields": "name"}}


def _target(**kw):
    p = make_puzzle(is_target=True, **kw)
    p.google_page_id = P
    return p


def _mini():
    p = make_puzzle(mini_of=7)
    p.google_page_id = P
    p.header_layout = "compact"
    p.given_ready = True
    return p


def _built_nothing(cog):
    cog._add_contribution_table.assert_not_awaited()
    cog._promote_compact.assert_not_awaited()
    cog.promote_tab_to_target.assert_not_awaited()


def _names(cog):
    return [t["name"] for t in cog.sheet_list.return_value["sheets"][0]["tables"]]


# -- the pure rule -----------------------------------------------------------

def test_anchored_tables_needs_column_a_and_an_expected_row():
    at_a3 = _table("A3", "x", 3, 0, LEGACY)
    at_a4 = _table("A4", "x", 4, 0, LEGACY)
    at_a9 = _table("A9", "x", 9, 0, LEGACY)
    at_f3 = _table("F3", "x", 3, 5, LEGACY)
    got = anchored_tables([at_a3, at_a4, at_a9, at_f3], (3, 4))
    assert [t["tableId"] for t in got] == ["A3", "A4"]
    assert anchored_tables(None, (3, 4)) == []


def test_header_matches_is_an_exact_prefix_of_one_of_the_bots_headers():
    assert header_matches(LEGACY, [LEGACY])
    assert header_matches(LEGACY + ["My notes", "Tries"], [LEGACY])
    assert header_matches(GIVEN, [LEGACY, GIVEN])
    assert not header_matches(["key", "Source", "Type"], [LEGACY])          # too short
    assert not header_matches(["key", "Type", "Source", "Content"], [LEGACY])  # reordered
    assert not header_matches(["Mine"] + LEGACY, [LEGACY])                  # not a prefix
    assert not header_matches(["key", "source", "Type", "Content"], [LEGACY])
    assert not header_matches([], [LEGACY])


# -- contribution (roll-up) Table --------------------------------------------

def test_a_renamed_roll_up_table_is_adopted_and_renamed_back():
    cog = _cog([_table("T", "Feeders by Sam", 3, 0, LEGACY)])
    sheets = asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [_rename("T", OURS)]       # the rename, nothing else
    assert sheets is not None and _names(cog) == [OURS]  # snapshot reusable, healed
    _built_nothing(cog)


@pytest.mark.parametrize("name", [
    "Feeders by Sam",           # renamed by a solver BEFORE the tab was moved here:
                                # _moved_table_renames only knows the bot's names
    "Contributions 111",        # the old page's name: a move whose rename was missed
    "Contributions 111_2",      # ... and Sheets' clash suffix on it
])
def test_after_a_move_the_table_is_named_for_the_tabs_new_page(name):
    """The name wanted comes from the tab's CURRENT page id, and the Table is
    recognised by place and header, so whatever it was called on the old page
    it ends up as this page's."""
    cog = _cog([_table("T", name, 3, 0, IMAGE + ["My notes"])])
    asyncio.run(cog._ensure_contribution_table(_target(), "DEST"))
    assert _requests(cog) == [_rename("T", contribution_table_name(P))]
    assert cog.batch_update.await_args.kwargs["spreadsheet_id"] == "DEST"
    _built_nothing(cog)


def test_a_correctly_named_table_costs_no_header_read_and_no_write():
    cog = _cog([_table("T", OURS, 3, 0, LEGACY)])
    assert asyncio.run(cog._ensure_contribution_table(_target(), "SS")) is not None
    assert cog._reads == [] and _requests(cog) == []


def test_only_the_table_right_in_both_position_and_headers_is_adopted():
    """One fixture, three Tables. Position alone would also pick the solver's
    Table at A5; headers alone would also pick the copy at F4. Either wrong rule
    sees two candidates (and so adopts nothing); the right one sees exactly T."""
    cog = _cog([
        _table("COPY", "My copy", 3, 5, LEGACY),         # right headers, wrong place
        _table("T", "Feeders by Sam", 3, 0, LEGACY),
        _table("SOLVER", "Guesses", 4, 0, ["Name", "Guess", "Who", "When"]),
    ])
    asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [_rename("T", OURS)]
    assert _names(cog) == ["My copy", OURS, "Guesses"]


def test_a_table_in_the_bots_place_with_other_headers_is_not_adopted_and_nothing_is_built_over_it():
    # Changed 2026-12-26. This used to expect the bot to go on and add its own
    # Table ("as before: no Table of ours"). On a real sheet that add lands on
    # the Table already there and Sheets refuses it with an error about
    # alternating background colours, which was then shown raw on the dashboard
    # (hand-test TB6, the roll-up renamed AND "Source" changed to "From"). Still
    # not adopted, still nothing renamed: now nothing is attempted either, and
    # the error says what to do.
    cog = _cog([_table("S", "Contributi", 3, 0, ["key", "From", "Type", "Content"])])
    with pytest.raises(UnrecognisedTable) as caught:
        asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [] and _names(cog) == ["Contributi"]
    _built_nothing(cog)
    # Plain words, naming the headings to put back; never the hidden key column.
    assert "Source, Type, Content" in str(caught.value)
    assert "key" not in str(caught.value) and "HttpError" not in str(caught.value)


def test_a_minis_unrecognised_table_names_the_minis_own_headings():
    cog = _cog([_table("S", "Mine", 4, 0, ["key", "Answer", "Size", "Notes"])])
    with pytest.raises(UnrecognisedTable, match="Answer, Length, Notes"):
        asyncio.run(cog._ensure_contribution_table(_mini(), "SS"))
    assert _requests(cog) == []
    _built_nothing(cog)


def test_a_table_elsewhere_on_the_tab_does_not_stop_the_bots_own_being_made():
    # Only a Table in the bot's own place stops it: a solver's table off to the
    # side (column F) is no reason to refuse, and the bot's Table is made as before.
    cog = _cog([_table("S", "Guesses", 3, 5, ["Name", "Guess"])])
    asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _names(cog) == ["Guesses"]
    cog._add_contribution_table.assert_awaited_once()


@pytest.mark.parametrize("row,col", [(3, 5), (9, 0), (0, 0)])
def test_a_table_with_the_bots_headers_somewhere_else_is_not_adopted(row, col):
    cog = _cog([_table("S", "My copy", row, col, LEGACY)])
    asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [] and _names(cog) == ["My copy"]
    cog._add_contribution_table.assert_awaited_once()


@pytest.mark.parametrize("cells", [
    LEGACY + ["My notes"],              # legacy four + a solver column
    IMAGE,                              # upgraded
    IMAGE + ["My notes", "Tries"],      # upgraded + solver columns
])
def test_solver_columns_after_the_bots_still_match_and_are_left_alone(cells):
    cog = _cog([_table("T", "Renamed", 3, 0, cells)])
    before = dict(cog.sheet_list.return_value["sheets"][0]["tables"][0]["range"])
    asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [_rename("T", OURS)]        # fields: name only, no range
    assert cog.sheet_list.return_value["sheets"][0]["tables"][0]["range"] == before
    _built_nothing(cog)


def test_a_compact_tabs_renamed_table_is_adopted_at_either_table_row():
    for row in (3, 4):                  # 0-based: tabs made before the spacer row keep 3
        cog = _cog([_table("T", "Renamed", row, 0, LEGACY)])
        p = _target()
        p.header_layout = "compact"
        asyncio.run(cog._ensure_contribution_table(p, "SS"))
        assert _requests(cog) == [_rename("T", OURS)]
        _built_nothing(cog)             # in particular: not promoted a second time


def test_two_tables_that_both_look_like_the_roll_up_adopts_neither():
    cog = _cog([_table("T1", "One", 3, 0, LEGACY), _table("T2", "Two", 4, 0, LEGACY)])
    with pytest.raises(AmbiguousTables):
        asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [] and _names(cog) == ["One", "Two"]
    _built_nothing(cog)                 # and no third Table, no columns opened


def test_a_rename_back_that_fails_is_raised_not_read_as_no_table():
    cog = _cog([_table("T", "Renamed", 3, 0, LEGACY)])
    cog.batch_update = AsyncMock(side_effect=RuntimeError("400"))
    with pytest.raises(RuntimeError, match="400"):
        asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _names(cog) == ["Renamed"]
    _built_nothing(cog)


# -- a mini's own Table (given answers) --------------------------------------

def test_a_minis_renamed_table_is_adopted_and_renamed_back():
    cog = _cog([_table("T", "Our answers", 4, 0, GIVEN)])
    assert asyncio.run(cog._ensure_contribution_table(_mini(), "SS")) is not None
    assert _requests(cog) == [_rename("T", OURS)]


def test_a_minis_table_with_solver_columns_after_notes_is_adopted():
    cog = _cog([_table("T", "Our answers", 4, 0, GIVEN + ["Clue", "By"])])
    asyncio.run(cog._ensure_contribution_table(_mini(), "SS"))
    assert _requests(cog) == [_rename("T", OURS)]


def test_each_kind_of_tab_adopts_only_its_own_kind_of_header():
    """Same place, the other kind's header: a mini's tab does not adopt a
    roll-up, and a target's tab does not adopt a given-answers Table."""
    # Since 2026-12-26 a Table in the bot's place that is not recognised stops
    # the render (UnrecognisedTable) where it used to go on and build over it.
    # What this test is about is unchanged: neither is adopted or renamed.
    cog = _cog([_table("T", "Renamed", 4, 0, LEGACY)])
    with pytest.raises(UnrecognisedTable):
        asyncio.run(cog._ensure_contribution_table(_mini(), "SS"))
    assert _requests(cog) == [] and _names(cog) == ["Renamed"]

    cog = _cog([_table("T", "Renamed", 3, 0, GIVEN)])
    with pytest.raises(UnrecognisedTable):
        asyncio.run(cog._ensure_contribution_table(_target(), "SS"))
    assert _requests(cog) == [] and _names(cog) == ["Renamed"]


def test_a_minis_tab_adopts_only_the_table_right_in_both_ways():
    cog = _cog([
        _table("COPY", "Copy", 4, 6, GIVEN),
        _table("SOLVER", "Mine", 3, 0, ["Word", "Len", "Notes"]),
        _table("T", "Our answers", 4, 0, GIVEN),
    ])
    asyncio.run(cog._ensure_contribution_table(_mini(), "SS"))
    assert _requests(cog) == [_rename("T", OURS)]
    assert _names(cog) == ["Copy", "Mine", OURS]


def test_two_tables_that_both_look_like_a_minis_adopts_neither():
    cog = _cog([_table("T1", "One", 3, 0, GIVEN), _table("T2", "Two", 4, 0, GIVEN)])
    with pytest.raises(AmbiguousTables):
        asyncio.run(cog._ensure_contribution_table(_mini(), "SS"))
    assert _requests(cog) == [] and _names(cog) == ["One", "Two"]


# -- the demote licence reads the same way -----------------------------------

def test_own_table_present_heals_a_rename():
    cog = _cog([_table("T", "Renamed", 3, 0, IMAGE + ["Mine"])])
    assert asyncio.run(cog._own_table_present(P, "SS")) is True
    assert _requests(cog) == [_rename("T", OURS)]


def test_own_table_present_is_false_for_a_solvers_table_and_for_two_candidates():
    cog = _cog([_table("S", "Guesses", 3, 0, ["Name", "Guess"]),
                _table("C", "Copy", 3, 5, LEGACY)])
    assert asyncio.run(cog._own_table_present(P, "SS")) is False
    cog = _cog([_table("T1", "One", 3, 0, LEGACY), _table("T2", "Two", 4, 0, GIVEN)])
    assert asyncio.run(cog._own_table_present(P, "SS")) is False
    assert _requests(cog) == []


def test_the_services_demote_licence_asks_the_cog():
    from bot.core.puzzle_service import PuzzleService
    svc = PuzzleService(MagicMock())
    cog = _cog([_table("T", "Renamed", 3, 0, LEGACY)])
    assert asyncio.run(svc._has_contribution_table(cog, _target())) is True
    assert _requests(cog) == [_rename("T", OURS)]
    cog = _cog([_table("S", "Guesses", 3, 0, ["Name", "Guess"])])
    assert asyncio.run(svc._has_contribution_table(cog, _target())) is False


# -- Evidence Table ----------------------------------------------------------

def _evidence_reconcile(cog, rows=None):
    return asyncio.run(cog.reconcile_table(
        page_id=P, desired_rows=rows if rows is not None else [[1, "Src", "note", "", ""]],
        data_col_count=5, table_name=EVIDENCE_TABLE_NAME,
        adopt=GoogleSheets.EVIDENCE_ADOPT))


def test_a_renamed_evidence_table_is_adopted_renamed_back_and_updated():
    cog = _cog([_table("T", "Clues", 0, 0, EVIDENCE)], title="Evidence")
    assert _evidence_reconcile(cog) is True
    reqs = _requests(cog)
    assert reqs[0] == _rename("T", EVIDENCE_TABLE_NAME)
    assert len(reqs) > 1                # and the reconcile went on to write the row
    assert "'note'" in str(reqs[1:])


def test_an_evidence_table_with_solver_columns_is_adopted_at_its_full_width():
    cog = _cog([_table("T", "Clues", 0, 0, EVIDENCE + ["Checked by"])], title="Evidence")
    assert _evidence_reconcile(cog) is True
    reqs = _requests(cog)
    assert reqs[0] == _rename("T", EVIDENCE_TABLE_NAME)
    resizes = [r["updateTable"]["table"]["range"] for r in reqs[1:] if "updateTable" in r]
    assert resizes and all(r["endColumnIndex"] == 6 for r in resizes)   # solver column kept


def test_only_the_evidence_table_right_in_both_ways_is_adopted():
    """Headers alone would also pick the copy at H1; position alone cannot be
    split on this tab (one anchor), so the wrong-headers case is the next test."""
    cog = _cog([_table("COPY", "Copy", 0, 7, EVIDENCE),
                _table("T", "Clues", 0, 0, EVIDENCE)], title="Evidence")
    assert _evidence_reconcile(cog) is True
    assert _requests(cog)[0] == _rename("T", EVIDENCE_TABLE_NAME)
    assert _names(cog) == ["Copy", EVIDENCE_TABLE_NAME]


@pytest.mark.parametrize("table", [
    _table("S", "Mine", 0, 0, ["id", "Puzzle", "Note", "Target Puzzle", "Logged At"]),
    _table("S", "Mine", 0, 0, EVIDENCE[:4]),            # a column short
    _table("S", "Mine", 2, 0, EVIDENCE),                # right headers, not at the top
    _table("S", "Mine", 0, 3, EVIDENCE),                # right headers, not at column A
])
def test_a_table_that_is_not_the_evidence_table_is_not_adopted(table):
    cog = _cog([table], title="Evidence")
    assert _evidence_reconcile(cog) is False
    assert _requests(cog) == [] and _names(cog) == ["Mine"]


def test_two_tables_that_both_look_like_evidence_adopts_neither():
    cog = _cog([_table("T1", "One", 0, 0, EVIDENCE), _table("T2", "Two", 0, 0, EVIDENCE)],
               title="Evidence")
    assert _evidence_reconcile(cog) is False
    assert _requests(cog) == [] and _names(cog) == ["One", "Two"]


def test_reconcile_without_adopt_still_refuses_a_renamed_table():
    cog = _cog([_table("T", "Clues", 0, 0, EVIDENCE)], title="Evidence")
    ok = asyncio.run(cog.reconcile_table(page_id=P, desired_rows=[[1, "a", "b", "", ""]],
                                         data_col_count=5, table_name=EVIDENCE_TABLE_NAME))
    assert ok is False and _requests(cog) == []


def test_refresh_evidence_asks_the_reconcile_to_adopt():
    from bot.core.puzzle_service import PuzzleService
    hunt = make_hunt()
    hunt.evidence_sheet_page_id, hunt.evidence_table_id = 55, 66
    gsheet = MagicMock()
    gsheet.EVIDENCE_ADOPT = GoogleSheets.EVIDENCE_ADOPT
    gsheet.reconcile_table = AsyncMock()
    svc = PuzzleService(MagicMock())
    svc._gsheet_cog = MagicMock(return_value=gsheet)
    with patch("bot.core.puzzle_service.EvidenceJsonDb") as edb, \
            patch("bot.core.puzzle_service.HuntJsonDb") as hdb:
        edb.get_all.return_value = []
        hdb.get_by_attr.return_value = None
        asyncio.run(svc.refresh_evidence(hunt))
    kwargs = gsheet.reconcile_table.await_args.kwargs
    assert kwargs["table_name"] == EVIDENCE_TABLE_NAME
    assert kwargs["adopt"] == ((0,), (EVIDENCE,))
