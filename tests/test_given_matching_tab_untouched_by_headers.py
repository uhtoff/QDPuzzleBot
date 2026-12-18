"""A puzzle's matching tab (an extra sheet with given_matching set) gets no header
cells from any path: its rows 1-2 are formulas. It still moves, changes colour and
takes its place with the puzzle's other tabs, exactly as a plain extra does.

Every test uses a puzzle with a plain extra (page 801), the matching extra (802)
and a solver's tab (803), so skipping too much or too little goes red. Real cog,
get_sheet / execute_with_retry patched by tests.test_files_mode_create.Recorder;
the cross-spreadsheet copy (move_puzzle_sheet) is replaced by a recorder of the
pages it is asked to move. No real Google calls.
"""
from unittest.mock import AsyncMock

from bot.core.constants import HEADER_COMPACT
from bot.store.puzzle_data import AdditionalSheetData
from tests.conftest import make_puzzle
from tests.test_files_mode_create import Recorder, _cog, _files_hunt, _sheet

MAIN, PLAIN, MATCHING, SOLVER = 800, 801, 802, 803


def _puzzle(file_id="", solved=False, **kw):
    p = make_puzzle(id=1, name="Soup Test", solved=solved, solution="ANSWER", **kw)
    p.google_page_id = MAIN
    p.google_sheet_id = file_id
    p.additional_sheets = [
        AdditionalSheetData(id=7, google_page_id=str(PLAIN), puzzle_id=1,
                            google_sheet_id=file_id),
        AdditionalSheetData(id=8, google_page_id=str(MATCHING), puzzle_id=1,
                            google_sheet_id=file_id, given_matching=True),
        AdditionalSheetData(id=9, google_page_id=str(SOLVER), puzzle_id=1,
                            google_sheet_id=file_id, solver_tab=True),
    ]
    return p


def _tabs():
    return [_sheet(MAIN, "Soup Test", 3), _sheet(PLAIN, "Scratch (Soup Test)", 4),
            _sheet(MATCHING, "Matching (Soup Test)", 5), _sheet(SOLVER, "Mine", 6),
            _sheet(1, "Other", 7)]


def _target_sheet(req):
    """The sheetId a request addresses, as a string."""
    body = next(iter(req.values()))
    for path in (("range",), ("properties",), ("start",), ("cell",)):
        node = body
        for key in path:
            node = node.get(key, {}) if isinstance(node, dict) else {}
        if isinstance(node, dict) and "sheetId" in node:
            return str(node["sheetId"])
    if "ranges" in body.get("rule", {}):
        return str(body["rule"]["ranges"][0]["sheetId"])
    return None


def _by_sheet(requests):
    """{sheetId: (header requests, placement requests)}. A placement request is an
    updateSheetProperties (index or tabColor); anything else on a tab is a header
    write (cells, formats, merges)."""
    out: dict = {}
    for r in requests:
        sid = _target_sheet(r)
        header, place = out.setdefault(sid, ([], []))
        (place if "updateSheetProperties" in r else header).append(r)
    return out


def _with_sheet(reqs, sid):
    """*reqs* re-addressed to sheet *sid* (to compare two tabs' placements)."""
    out = []
    for r in reqs:
        props = dict(r["updateSheetProperties"]["properties"], sheetId=sid)
        out.append({"updateSheetProperties": dict(r["updateSheetProperties"],
                                                  properties=props)})
    return out


def _assert_header_only_on_plain(requests):
    got = _by_sheet(requests)
    # A request whose sheet could not be located is filed under None: an
    # unrecognised request shape fails here instead of passing silently.
    assert None not in got
    plain_header, plain_place = got[str(PLAIN)]
    match_header, match_place = got[str(MATCHING)]
    solver_header, solver_place = got[str(SOLVER)]
    assert any("updateCells" in r for r in plain_header)     # the plain extra gets its header
    assert match_header == [] and solver_header == []        # neither of the other two does
    # ... but both are placed and coloured exactly as the plain extra is.
    assert plain_place
    assert _with_sheet(match_place, str(PLAIN)) == _with_sheet(plain_place, str(PLAIN))
    assert _with_sheet(solver_place, str(PLAIN)) == _with_sheet(plain_place, str(PLAIN))
    return got


def _mover(cog):
    moved = []

    async def move(to_solved, page, tab_name):
        moved.append((to_solved, int(page)))
        return int(page) + 1000
    cog.move_puzzle_sheet = move
    cog.get_page_name_by_id = AsyncMock(return_value="tab")
    return moved


# ------------------------------------------------------------------ solve

def test_solving_writes_no_header_into_the_matching_tab():
    """Tabs hunt with a solved spreadsheet: one header batch on the live
    spreadsheet, then every tab, the matching one included, crosses over."""
    rec = Recorder(sheets_by_id={"LIVE": _tabs()})
    cog = _cog()
    moved = _mover(cog)
    puzzle = _puzzle()
    rec.run(cog.move_puzzle_to_solved_sheet(puzzle))

    [(_, sid, body)] = rec.batches
    assert sid == "LIVE"
    got = _assert_header_only_on_plain(body["requests"])
    assert ({"updateSheetProperties": {"properties": {"sheetId": str(MATCHING), "index": 5},
                                       "fields": "index"}}
            in got[str(MATCHING)][1])                         # to the end, with the others
    assert moved == [(True, PLAIN), (True, MATCHING), (True, SOLVER), (True, MAIN)]
    assert [(s.google_page_id, s.on_solved_sheet) for s in puzzle.additional_sheets] == [
        (PLAIN + 1000, True), (MATCHING + 1000, True), (SOLVER + 1000, True)]


def test_solving_without_a_solved_spreadsheet_writes_no_header_into_the_matching_tab():
    rec = Recorder(sheets_by_id={"LIVE": _tabs()})
    cog = _cog()
    cog.get_solved_sheet_id = lambda: ""
    moved = _mover(cog)
    rec.run(cog.move_puzzle_to_solved_sheet(_puzzle()))

    [(_, _, body)] = rec.batches
    _assert_header_only_on_plain(body["requests"])
    assert moved == []


def test_solving_in_a_files_hunt_writes_no_header_into_the_matching_tab():
    """Own file: the batch runs in the file and the file moves; the tabs stay put
    (so the placement is the colour alone, the same for every extra)."""
    rec = Recorder(sheets_by_id={"FILE1": _tabs()})
    cog = _cog()
    cog.move_file = AsyncMock(return_value=["FOLDER"])
    moved = _mover(cog)
    rec.run(cog.move_puzzle_to_solved_sheet(_puzzle(file_id="FILE1"), hunt=_files_hunt()))

    [(_, sid, body)] = rec.batches
    assert sid == "FILE1"
    _assert_header_only_on_plain(body["requests"])
    cog.move_file.assert_awaited_once()
    assert moved == []


def test_solving_a_mini_in_a_files_hunt_writes_no_header_into_its_matching_tab():
    """A mini's tabs are in its parent's file: each goes to the end of that file."""
    rec = Recorder(sheets_by_id={"MMFILE": _tabs()})
    cog = _cog()
    cog.move_file = AsyncMock()
    _mover(cog)
    rec.run(cog.move_puzzle_to_solved_sheet(_puzzle(file_id="MMFILE", mini_of=40),
                                            hunt=_files_hunt()))

    [(_, sid, body)] = rec.batches
    assert sid == "MMFILE"
    got = _assert_header_only_on_plain(body["requests"])
    assert any(r["updateSheetProperties"]["fields"] == "index" for r in got[str(MATCHING)][1])
    cog.move_file.assert_not_awaited()


# ---------------------------------------------------------------- unsolve

def test_unsolving_writes_no_header_into_the_matching_tab():
    """Tabs hunt: every extra comes back from the solved spreadsheet on its own
    flag, then one batch re-places, un-colours and clears the header."""
    rec = Recorder(sheets_by_id={"LIVE": _tabs()})
    cog = _cog()
    moved = _mover(cog)
    puzzle = _puzzle(solved=True)
    puzzle.on_solved_sheet = True
    for s in puzzle.additional_sheets:
        s.on_solved_sheet = True
    # Page ids as the solved spreadsheet knows them; each moves back to +1000.
    for s, page in zip(puzzle.additional_sheets, (PLAIN - 1000, MATCHING - 1000, SOLVER - 1000)):
        s.google_page_id = str(page)
    puzzle.google_page_id = MAIN - 1000
    rec.run(cog.restore_puzzle_from_solved_sheet(puzzle, restore_index=4))

    [(_, sid, body)] = rec.batches
    assert sid == "LIVE"
    got = _assert_header_only_on_plain(body["requests"])
    assert {"updateSheetProperties": {"properties": {"sheetId": MATCHING, "index": 4},
                                      "fields": "index"}} in got[str(MATCHING)][1]
    assert moved == [(False, MAIN - 1000), (False, PLAIN - 1000), (False, MATCHING - 1000),
                     (False, SOLVER - 1000)]
    assert [s.on_solved_sheet for s in puzzle.additional_sheets] == [False, False, False]


def test_unsolving_in_a_files_hunt_writes_no_header_into_the_matching_tab():
    rec = Recorder(sheets_by_id={"FILE1": _tabs()})
    cog = _cog()
    cog.move_file = AsyncMock(return_value=["SOLVEDFOLDER"])
    _mover(cog)
    rec.run(cog.restore_puzzle_from_solved_sheet(_puzzle(file_id="FILE1", solved=True),
                                                 hunt=_files_hunt()))

    [(_, sid, body)] = rec.batches
    assert sid == "FILE1"
    _assert_header_only_on_plain(body["requests"])


# ------------------------------------------------------- answers, rename

def test_a_compact_answer_update_skips_the_matching_tab():
    """Compact extras show the answer in their status cell; the matching tab's
    row 1 is a formula, so it is left alone (as a solver's tab is)."""
    rec = Recorder()
    cog = _cog()
    puzzle = _puzzle()
    puzzle.header_layout = HEADER_COMPACT
    rec.run(cog.update_solution(puzzle))

    [(_, _, body)] = rec.batches
    pages = {_target_sheet(r) for r in body["requests"]}
    assert pages == {str(MAIN), str(PLAIN)}


def test_a_rename_retitles_the_matching_tab_and_writes_no_cells_into_it():
    """The matching tab's title carries the puzzle's name like any bot extra's,
    so it follows a rename; nothing else on it is written."""
    tabs = [_sheet(PLAIN, "Scratch (Old)", 4), _sheet(MATCHING, "Matching (Old)", 5),
            _sheet(SOLVER, "Mine (Old)", 6)]
    rec = Recorder(sheets_by_id={"LIVE": tabs})
    cog = _cog()
    puzzle = _puzzle()
    changed = rec.run(cog.rename_extra_tabs(puzzle, "Old"))

    assert [(s.id, t) for s, t in changed] == [(7, "Scratch (Soup Test)"),
                                               (8, "Matching (Soup Test)")]
    [(_, _, body)] = rec.batches
    assert all("updateSheetProperties" in r for r in body["requests"])
    assert [_target_sheet(r) for r in body["requests"]] == [str(PLAIN), str(MATCHING)]
