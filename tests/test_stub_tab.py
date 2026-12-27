"""The note left where a tab used to be, and the empty file a tab moves into
(sheet engine stage 3). Wording: plan 2026-12-24-sheet-engine-stage-3, decision 5."""
import datetime
from unittest.mock import AsyncMock, patch

import pytest

from tests.test_move_puzzle_sheet_ordering import make_sheets_cog

GONE = datetime.datetime(2026, 12, 24, 15, 0, tzinfo=datetime.timezone.utc)
URL = "https://docs.google.com/spreadsheets/d/NEW/edit#gid=5"


def _cells(requests):
    (req,) = requests
    return req["updateCells"]


def test_stub_cells_say_where_the_puzzle_went():
    cog = make_sheets_cog()
    cells = _cells(cog._stub_cell_requests(900, "Hall of Mirrors", URL, GONE))
    values = [row["values"][0] for row in cells["rows"]]
    assert [v["userEnteredValue"]["stringValue"] for v in values] == [
        "Hall of Mirrors has moved.",
        "Open it in its new place",
        "This tab will be removed at 15:00 UTC.",
    ]
    assert values[1]["textFormatRuns"] == [{"startIndex": 0, "format": {"link": {"uri": URL}}}]
    assert "textFormatRuns" not in values[0] and "textFormatRuns" not in values[2]
    assert cells["range"] == {"sheetId": 900, "startRowIndex": 0, "endRowIndex": 3,
                              "startColumnIndex": 0, "endColumnIndex": 1}


def test_stub_time_is_shown_in_utc_whatever_zone_it_is_given_in():
    cog = make_sheets_cog()
    plus_two = datetime.timezone(datetime.timedelta(hours=2))
    at = datetime.datetime(2026, 12, 24, 17, 5, tzinfo=plus_two)
    cells = _cells(cog._stub_cell_requests(1, "Kid", URL, at))
    assert cells["rows"][2]["values"][0]["userEnteredValue"]["stringValue"] == (
        "This tab will be removed at 15:05 UTC.")


def test_a_name_that_looks_like_a_formula_is_written_as_text():
    cog = make_sheets_cog()
    cells = _cells(cog._stub_cell_requests(1, "=SUM(A1)", URL, GONE))
    assert cells["rows"][0]["values"][0]["userEnteredValue"] == {
        "stringValue": "=SUM(A1) has moved."}


def _titles(*titles):
    return {"sheets": [{"properties": {"sheetId": i, "title": t}} for i, t in enumerate(titles)]}


@pytest.mark.asyncio
async def test_write_stub_tab_adds_a_uniquely_named_tab_and_fills_it():
    cog = make_sheets_cog()
    with patch.object(cog, "sheet_list", new=AsyncMock(return_value=_titles("Moved", "Kid"))), \
         patch.object(cog, "create_blank_tab", new=AsyncMock(return_value=900)) as blank, \
         patch.object(cog, "batch_update", new=AsyncMock()) as batch:
        page = await cog.write_stub_tab("OLD", "Moved", "Kid", URL, GONE, index=4)
    assert page == 900
    wanted = cog._unique_name("Moved", ["Moved", "Kid"])
    assert wanted != "Moved"
    blank.assert_awaited_once_with("OLD", wanted, 4)
    batch.assert_awaited_once_with(
        {"requests": cog._stub_cell_requests(900, "Kid", URL, GONE)}, spreadsheet_id="OLD")


@pytest.mark.asyncio
async def test_write_stub_tab_removes_the_tab_when_it_cannot_be_filled():
    cog = make_sheets_cog()
    with patch.object(cog, "sheet_list", new=AsyncMock(return_value=_titles())), \
         patch.object(cog, "create_blank_tab", new=AsyncMock(return_value=900)), \
         patch.object(cog, "batch_update", new=AsyncMock(side_effect=RuntimeError("500"))), \
         patch.object(cog, "delete_sheet_tab", new=AsyncMock()) as delete:
        with pytest.raises(RuntimeError, match="500"):
            await cog.write_stub_tab("OLD", "Moved", "Kid", URL, GONE)
    delete.assert_awaited_once_with(900, "OLD")


TEMPLATE = [{"sheetId": 1, "title": "REFERENCE", "hidden": False},
            {"sheetId": 2, "title": "Template", "hidden": True}]


@pytest.mark.asyncio
async def test_new_empty_file_returns_the_copy_and_its_template_tabs():
    cog = make_sheets_cog()
    with patch.object(cog, "copy_template", new=AsyncMock(return_value="FILE")) as copy, \
         patch.object(cog, "template_tabs", new=AsyncMock(return_value=TEMPLATE)):
        assert await cog.new_empty_file("Kid", "FOLDER") == ("FILE", TEMPLATE)
    copy.assert_awaited_once_with("Kid", "FOLDER")


@pytest.mark.asyncio
async def test_new_empty_file_deletes_the_copy_when_the_template_cannot_be_read():
    cog = make_sheets_cog()
    with patch.object(cog, "copy_template", new=AsyncMock(return_value="FILE")), \
         patch.object(cog, "template_tabs", new=AsyncMock(side_effect=RuntimeError("500"))), \
         patch.object(cog, "delete_file", new=AsyncMock()) as delete:
        with pytest.raises(RuntimeError, match="500"):
            await cog.new_empty_file("Kid", "FOLDER")
    delete.assert_awaited_once_with("FILE")


@pytest.mark.asyncio
async def test_finish_empty_file_trims_exactly_as_a_new_puzzle_file_is_trimmed():
    cog = make_sheets_cog()
    with patch.object(cog, "batch_update", new=AsyncMock()) as batch:
        await cog.finish_empty_file("FILE", TEMPLATE)
    batch.assert_awaited_once_with(
        {"requests": cog._template_trim_requests(TEMPLATE)}, spreadsheet_id="FILE")
    assert {"deleteSheet": {"sheetId": 2}} in cog._template_trim_requests(TEMPLATE)


@pytest.mark.asyncio
async def test_delete_tabs_is_one_batch():
    cog = make_sheets_cog()
    with patch.object(cog, "batch_update", new=AsyncMock()) as batch:
        await cog.delete_tabs("OLD", [11, "12"])
    batch.assert_awaited_once_with(
        {"requests": [{"deleteSheet": {"sheetId": 11}}, {"deleteSheet": {"sheetId": 12}}]},
        spreadsheet_id="OLD")


@pytest.mark.asyncio
async def test_delete_tabs_with_nothing_to_delete_makes_no_call():
    cog = make_sheets_cog()
    with patch.object(cog, "batch_update", new=AsyncMock()) as batch:
        await cog.delete_tabs("OLD", [])
    batch.assert_not_awaited()


# --- has a tab been typed in since? --------------------------------------------

async def _prints(answer, pages):
    from unittest.mock import AsyncMock, MagicMock, patch
    cog, api = make_sheets_cog(), MagicMock()
    with patch("bot.cogs.puzzles_gsheet.get_sheet", return_value=api), \
            patch("bot.cogs.puzzles_gsheet.execute_with_retry", new=AsyncMock(return_value=answer)):
        return await cog.tab_fingerprints("SHEET", pages), api


def _range(values, **grid):
    return {"valueRange": {"values": values}, "dataFilters": [{"gridRange": grid}]}


@pytest.mark.asyncio
async def test_fingerprints_go_by_tab_id_whatever_order_google_answers_in():
    """Shape probed live 2026-12-27. Tab 0's id is left out of Google's JSON."""
    before, api = await _prints(
        {"valueRanges": [_range([["b"]], sheetId=12), _range([["a"]])]}, ["0", 12])
    after, _ = await _prints(
        {"valueRanges": [_range([["a"]], sheetId=0), _range([["b", "=A1"]], sheetId=12)]},
        ["0", "12"])
    assert list(before) == ["0", "12"]
    assert before["0"] == after["0"] and before["12"] != after["12"]
    body = api.values().batchGetByDataFilter.call_args.kwargs["body"]
    assert body["valueRenderOption"] == "FORMULA"


@pytest.mark.asyncio
async def test_a_tab_missing_from_the_answer_is_an_error_not_an_unedited_tab():
    with pytest.raises(RuntimeError, match="12"):
        await _prints({"valueRanges": [_range([["a"]], sheetId=11)]}, ["11", "12"])
