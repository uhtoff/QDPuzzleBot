"""reconcile_table whole-row mode (stage 4c): stacked Tables need whole sheet rows."""
import asyncio

from tests.test_contribution_table_requests import _cog, _header_rows


def _setup(cog, values, table_range, name="Meta Matching 900"):
    cog.get_spreadsheet_id = lambda: "LIVE"

    async def _sheet_list(spreadsheet_id=None):
        return {"sheets": [{"properties": {"sheetId": 900, "title": "Meta", "index": 0,
                                           "gridProperties": {"rowCount": 1000}},
                            "tables": [{"tableId": "T1", "name": name,
                                        "range": {"sheetId": 900, **table_range}}]}]}
    cog.sheet_list = _sheet_list
    reads = []

    async def _values_get(spreadsheet_id, a1_range):
        reads.append(a1_range)
        return {"values": values}

    sent = []

    async def _batch(body, spreadsheet_id=None, retry_ambiguous=True):
        sent.append(dict(body, _retry_ambiguous=retry_ambiguous))

    cog._values_get = _values_get
    cog.batch_update = _batch
    return sent, reads


def _flat(sent):
    return [r for body in sent for r in body["requests"]]


def test_whole_rows_exact_requests():
    cog = _cog()
    values = [[], [], [], ["key", "A", "B"]] + [[f"m:{i}", f"P{i}", ""] for i in (1, 2, 3)]
    sent, reads = _setup(cog, values, {"startRowIndex": 3, "endRowIndex": 7,
                                       "startColumnIndex": 0, "endColumnIndex": 9})
    desired = [["m:1", "P1", ""], ["m:3", "P3", ""], ["m:4", "P4", ""]]
    asyncio.run(cog.reconcile_table(page_id=900, data_col_count=3, desired_rows=desired,
                                    table_name="Meta Matching 900", whole_rows=True))
    flat = _flat(sent)
    assert [next(iter(r)) for r in flat] == [
        "updateCells", "updateCells", "deleteDimension", "insertDimension",
        "updateCells", "updateTable"]
    assert [flat[i]["updateCells"]["range"]["startRowIndex"] for i in (0, 1)] == [4, 6]
    assert flat[2]["deleteDimension"]["range"] == {
        "sheetId": 900, "dimension": "ROWS", "startIndex": 5, "endIndex": 6}
    assert flat[3]["insertDimension"] == {
        "range": {"sheetId": 900, "dimension": "ROWS", "startIndex": 6, "endIndex": 7},
        "inheritFromBefore": True}
    assert flat[4]["updateCells"]["range"]["startRowIndex"] == 6
    assert flat[4]["updateCells"]["rows"][0]["values"][0] == {
        "userEnteredValue": {"stringValue": "m:4"}}
    rng = flat[5]["updateTable"]["table"]["range"]
    assert (rng["startRowIndex"], rng["endRowIndex"]) == (3, 7)
    assert sent[-1]["_retry_ambiguous"] is False
    assert reads == ["'Meta'!A1:I7"]


def test_whole_rows_does_not_adopt_rows_below():
    cog = _cog()
    values = [[], [], [], ["key", "A"], ["m:1", "P1"], [], [], [], ["a:9:1", "x"]]
    sent, reads = _setup(cog, values, {"startRowIndex": 3, "endRowIndex": 5,
                                       "startColumnIndex": 0, "endColumnIndex": 2})
    asyncio.run(cog.reconcile_table(page_id=900, data_col_count=2,
                                    desired_rows=[["m:1", "P1"]],
                                    table_name="Meta Matching 900", whole_rows=True))
    flat = _flat(sent)
    kinds = [next(iter(r)) for r in flat]
    assert "deleteDimension" not in kinds and "insertDimension" not in kinds
    assert reads[0].endswith("5")
    for r in flat:
        for body in r.values():
            rg = body.get("range") or body.get("table", {}).get("range", {})
            assert rg.get("startRowIndex", 0) != 8


def test_whole_rows_no_table_writes_nothing():
    cog = _cog()
    sent, _ = _setup(cog, [], {"startRowIndex": 3, "endRowIndex": 4,
                                "startColumnIndex": 0, "endColumnIndex": 2}, name="x")
    # table_name matches nothing and a Table is present -> already refused; use no tables
    async def _sl(spreadsheet_id=None):
        return {"sheets": [{"properties": {"sheetId": 900, "title": "Meta"}}]}
    cog.sheet_list = _sl
    asyncio.run(cog.reconcile_table(page_id=900, data_col_count=2, desired_rows=[["m:1", "P"]],
                                    table_name="Meta Matching 900", whole_rows=True))
    assert sent == []


def test_default_mode_unchanged():
    cog = _cog()
    values = _header_rows() + [[f"feeds:{i}", f"P{i}", "Feeder", "", "", f"note{i}"]
                               for i in range(1, 5)]
    sent, _ = _setup(cog, values, {"startRowIndex": 4, "endRowIndex": 9,
                                   "startColumnIndex": 0, "endColumnIndex": 6},
                     name="Contributions 900")
    desired = [["feeds:2", "P2", "Feeder", ""], ["feeds:4", "P4", "Feeder", ""],
               ["feeds:9", "P9", "Feeder", ""]]
    asyncio.run(cog.reconcile_table(page_id=900, data_col_count=4, desired_rows=desired,
                                    table_name="Contributions 900", grey_below=True))
    flat = _flat(sent)
    assert [next(iter(r)) for r in flat] == [
        "updateCells", "updateCells", "deleteRange", "deleteRange", "updateCells",
        "updateTable", "repeatCell", "repeatCell"]
    assert sent[-1]["_retry_ambiguous"] is False
