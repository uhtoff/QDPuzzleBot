"""Cut-over from the old Unassigned Feeders tab on the refresh that creates the Meta Matching tab."""
from unittest.mock import AsyncMock, MagicMock, patch

from googleapiclient.errors import HttpError

from bot.cogs.puzzles_gsheet import GoogleSheets
from bot.core import matching
from tests.conftest import make_hunt


# -- pure helpers ---------------------------------------------------------

def test_old_tab_notes_skips_header_blank_notes_and_non_numeric_ids():
    values = [
        ["id", "Puzzle", "Answer", "Length", "Notes"],
        ["5", "Five", "CAT", "3", "try anagram"],
        ["6", "Six", "DOG", "3", ""],
        ["7", "Seven", "EEL", "3"],
        ["x", "Junk", "", "", "stray"],
        ["8", "Eight", "", "", "   "],
        ["9", "Nine", "", "", "keep"],
    ]
    assert matching.old_tab_notes(values) == {5: "try anagram", 9: "keep"}


def test_first_row_by_puzzle_picks_first_of_several_answers_and_placeholders():
    keys = ["id", "a:5:50", "a:5:51", "p:6", "", "a:7:70", "a:7:71", "junk"]
    assert matching.first_row_by_puzzle(keys) == {5: 1, 6: 3, 7: 5}


# -- service cut-over -----------------------------------------------------

def _gsheet(feeder_keys, old_values, rename_error=None, old_title="Unassigned Feeders"):
    g = MagicMock()
    g.create_blank_tab = AsyncMock(return_value=42)
    g.ensure_matching_tab = AsyncMock(return_value=(7, 8))
    g.reconcile_table = AsyncMock()
    g.get_spreadsheet_id = MagicMock(return_value="SS")
    g._sheet_props_request = GoogleSheets._sheet_props_request
    g.get_page_name_by_id = AsyncMock(return_value=old_title)
    g._values_get = AsyncMock(side_effect=[
        {"values": old_values},
        {"values": [[k] for k in feeder_keys]},
    ])
    g.batch_update = AsyncMock()
    g.sheet_list = AsyncMock(return_value={"sheets": [
        {"properties": {"sheetId": 99, "title": old_title}},
        {"properties": {"sheetId": 42, "title": "Meta Matching"},
         "tables": [{"name": "MatchingFeeders", "range": {
             "sheetId": 42, "startRowIndex": 10, "endRowIndex": 10 + len(feeder_keys),
             "startColumnIndex": 0, "endColumnIndex": 6}}]},
    ]})
    return g


def _hunt(old=99):
    return make_hunt(matching_sheet_page_id=None, matching_metas_table_id=None,
                     matching_feeders_table_id=None, unassigned_sheet_page_id=old)


def _svc(g):
    from bot.core.puzzle_service import PuzzleService
    bot = MagicMock()
    bot.get_cog.return_value = g
    return PuzzleService(bot)


async def _run(hunt, g):
    with patch("bot.core.puzzle_service.HuntJsonDb") as hdb, \
            patch("bot.core.puzzle_service.TagGroupJsonDb") as groups, \
            patch("bot.core.puzzle_service.PuzzleJsonDb") as puzzles:
        hdb.get_by_attr.return_value = None  # no fresher row: use the caller's object
        puzzles.get_all_from_hunt.return_value = []
        groups.get_all.return_value = []
        await _svc(g).refresh_matching_tab(hunt)


def _requests(g):
    return [r for c in g.batch_update.await_args_list for r in c.args[0]["requests"]]


OLD = [
    ["id", "Puzzle", "Answer", "Length", "Notes"],
    ["5", "Five", "CAT", "3", "two-answer note"],
    ["6", "Six", "", "", "placeholder note"],
    ["7", "Seven", "EEL", "3", ""],
]
KEYS = ["id", "a:5:50", "a:5:51", "p:6", "a:7:70"]


async def test_cutover_copies_notes_to_first_rows_then_renames_last():
    g = _gsheet(KEYS, OLD)
    await _run(_hunt(), g)
    reqs = _requests(g)
    rename = [r for r in reqs if "updateSheetProperties" in r]
    assert rename == [{"updateSheetProperties": {
        "properties": {"sheetId": 99, "title": "Unassigned Feeders (old)"}, "fields": "title"}}]
    cells = [r["updateCells"] for r in reqs if "updateCells" in r]
    written = {c["range"]["startRowIndex"]: c["rows"][0]["values"][0]["userEnteredValue"]
               for c in cells}
    # puzzle 5 -> its FIRST row only (sheet row 10+1), puzzle 6 -> row 10+3, 7 has no note
    assert written == {11: {"stringValue": "two-answer note"},
                       13: {"stringValue": "placeholder note"}}
    assert all(c["range"]["startColumnIndex"] == 5 and c["range"]["sheetId"] == 42
               for c in cells)
    batches = g.batch_update.await_args_list
    assert len(batches) == 2  # ONE notes batch, then the rename
    assert "updateCells" in batches[0].args[0]["requests"][0]
    assert "updateSheetProperties" in batches[1].args[0]["requests"][0]


async def test_rename_failure_does_not_stop_the_refresh():
    err = HttpError(MagicMock(status=404), b"gone")
    g = _gsheet(KEYS, OLD)
    g.batch_update = AsyncMock(side_effect=[None, err])
    hunt = _hunt()
    await _run(hunt, g)
    assert hunt.matching_sheet_page_id == 42
    assert g.reconcile_table.await_count == 2


async def test_no_old_tab_means_no_rename_and_no_notes():
    g = _gsheet(KEYS, OLD)
    await _run(_hunt(old=None), g)
    g.batch_update.assert_not_awaited()
    g._values_get.assert_not_awaited()


async def test_old_tab_missing_from_the_sheet_means_no_cutover():
    g = _gsheet(KEYS, OLD)
    await _run(_hunt(old=555), g)  # hand-deleted: page 555 is not in the snapshot
    g.batch_update.assert_not_awaited()
    g._values_get.assert_not_awaited()
    assert g.reconcile_table.await_count == 2


async def test_already_renamed_old_tab_means_no_cutover_work():
    g = _gsheet(KEYS, OLD, old_title="Unassigned Feeders (old)")
    hunt = make_hunt(matching_sheet_page_id=42, matching_metas_table_id=7,
                     matching_feeders_table_id=8, unassigned_sheet_page_id=99)
    await _run(hunt, g)
    g.batch_update.assert_not_awaited()
    g._values_get.assert_not_awaited()
    g.get_page_name_by_id.assert_not_awaited()


async def test_feeders_reconcile_failure_leaves_cutover_pending_then_retry_finishes_it():
    g = _gsheet(KEYS, OLD)
    # Second refresh re-reads the old notes: A:E again, then the feeder keys.
    g._values_get = AsyncMock(side_effect=[
        {"values": OLD}, {"values": OLD}, {"values": [[k] for k in KEYS]}])
    g.reconcile_table = AsyncMock(side_effect=[RuntimeError("quota"), None, None])
    hunt = _hunt()
    try:
        await _run(hunt, g)
        raise AssertionError("should have raised")
    except RuntimeError:
        pass
    g.batch_update.assert_not_awaited()  # no notes copied, NO rename
    assert hunt.matching_sheet_page_id == 42  # the new tab itself was kept
    await _run(hunt, g)  # the old tab still has its original title -> pending
    reqs = _requests(g)
    assert any("updateCells" in r for r in reqs)
    assert [r["updateSheetProperties"]["properties"]["title"]
            for r in reqs if "updateSheetProperties" in r] == ["Unassigned Feeders (old)"]


async def test_a_retried_cutover_never_overwrites_a_note_typed_on_the_new_tab():
    # The old tab's rename failed last time, so this refresh copies the old notes
    # again. Puzzle 5's first Feeders row already has a note (the copy, or one a
    # solver has typed since): it is left alone; puzzle 6's empty cell is filled (M7).
    g = _gsheet(KEYS, OLD)
    g._values_get = AsyncMock(side_effect=[
        {"values": OLD},
        {"values": [["id", "", "", "", "", "Notes"],
                    ["a:5:50", "Five", "CAT", "3", "", "typed on the new tab"],
                    ["a:5:51", "Five", "DOG", "3"],
                    ["p:6"],
                    ["a:7:70", "Seven", "EEL", "3", "", ""]]},
    ])
    await _run(_hunt(), g)
    reqs = _requests(g)
    cells = [r["updateCells"] for r in reqs if "updateCells" in r]
    written = {c["range"]["startRowIndex"]: c["rows"][0]["values"][0]["userEnteredValue"]
               for c in cells}
    assert written == {13: {"stringValue": "placeholder note"}}
    # Still the read of the bot's key column, out to Notes: column F here, and one
    # further is read because Notes is G on a tab with "Target of" (2026-12-11).
    assert g._values_get.await_args_list[1].args[1] == "'Meta Matching'!A11:G15"
