"""GoogleSheets.ensure_matching_tab: the Meta Matching tab's creation batch."""
import asyncio

from tests.test_contribution_table_requests import _cog


def _run():
    cog = _cog()
    cog.get_spreadsheet_id = lambda: "LIVE"
    calls = []

    async def fake(body, spreadsheet_id=None):
        calls.append(body)
        reqs = body["requests"]
        ids = iter(["TM", "TF"])
        return {"replies": [{"addTable": {"table": {"tableId": next(ids)}}}
                            if "addTable" in r else {} for r in reqs]}

    cog.batch_update = fake
    typed = []

    async def fake_name(page_id, spreadsheet_id=None):
        return "Meta Matching"

    async def fake_typed(spreadsheet_id, a1_range, values):
        typed.append((a1_range, values, len(calls)))

    cog.get_page_name_by_id = fake_name
    cog._values_update_user_entered = fake_typed
    result = asyncio.run(cog.ensure_matching_tab(900))
    assert len(calls) == 1
    _run.typed = typed
    return result, calls[0]["requests"]


def _of(reqs, kind):
    return [r[kind] for r in reqs if kind in r]


def test_returns_table_ids_in_request_order_metas_first():
    (metas, feeders), _ = _run()
    assert (metas, feeders) == ("TM", "TF")


def test_two_tables_with_names_and_ranges_only():
    _, reqs = _run()
    metas, feeders = [t["table"] for t in _of(reqs, "addTable")]
    assert metas["name"] == "MatchingMetas" and feeders["name"] == "MatchingFeeders"
    assert metas["range"] == {"sheetId": 900, "startRowIndex": 3, "endRowIndex": 4,
                              "startColumnIndex": 0, "endColumnIndex": 8}
    assert feeders["range"] == {"sheetId": 900, "startRowIndex": 6, "endRowIndex": 7,
                                "startColumnIndex": 0, "endColumnIndex": 6}
    # No columnProperties: they make Sheets pad the Table and shift the header
    # names right (live, 2026-11-29). Names come from the header cells.
    assert "columnProperties" not in metas and "columnProperties" not in feeders


def test_header_rows_written_before_tables():
    _, reqs = _run()
    kinds = [next(iter(r)) for r in reqs]
    first_table = kinds.index("addTable")
    headers = {}
    for i, r in enumerate(reqs):
        if "updateCells" in r and r["updateCells"]["start"]["rowIndex"] != 0:
            assert i < first_table
            st = r["updateCells"]["start"]
            headers[st["rowIndex"]] = [v["userEnteredValue"]["stringValue"]
                                       for v in r["updateCells"]["rows"][0]["values"]
                                       if "stringValue" in v.get("userEnteredValue", {})]
    assert headers[3] == ["key", "Meta", "Answer", "Assigned", "Unsolved", "Expected",
                          "Need", "Notes"]
    assert headers[6] == ["key", "Puzzle", "Answer", "Length", "Assigned to", "Notes"]


def test_row1_formulas_typed_after_the_tables_exist():
    # USER_ENTERED values write, after the batch that creates the Tables: a
    # batchUpdate formulaValue left Table references unresolved (#ERROR!, live).
    _, reqs = _run()
    assert not any("updateCells" in r and r["updateCells"]["start"]["rowIndex"] == 0
                   for r in reqs)
    [(a1, values, batches_before)] = _run.typed
    assert batches_before == 1
    assert a1 == "'Meta Matching'!B1:G1"
    assert values == [[
        "Answers still needed:", '=IFERROR(SUMIF(MatchingMetas[Need],">0"),0)',
        "Unassigned:",
        '=IFERROR(COUNTIFS(MatchingFeeders[Puzzle],"<>",MatchingFeeders[Assigned to],""),0)',
        "",
        '=IFERROR(LET(h, E1 - SUM(MAP(MatchingFeeders[Puzzle], MatchingFeeders[Assigned to], '
        'LAMBDA(p,a, SUBTOTAL(103,p)*(a="")))), '
        'IF(h>0, "⚠ "&h&" unassigned hidden by a filter - reapply it", "")),"")']]
    assert "OFFSET" not in values[0][5]


def test_conditional_rule_tab_pin_and_hidden_key_column():
    _, reqs = _run()
    rule = _of(reqs, "addConditionalFormatRule")[0]["rule"]
    assert rule["booleanRule"]["condition"] == {
        "type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": '=$E8<>""'}]}
    rng = rule["ranges"][0]
    assert (rng["startRowIndex"], rng["startColumnIndex"], rng["endColumnIndex"]) == (7, 0, 6)
    assert "endRowIndex" not in rng
    fmt = rule["booleanRule"]["format"]["textFormat"]
    assert fmt["italic"] is True
    assert fmt["foregroundColorStyle"]["rgbColor"] == {"red": 0.6, "green": 0.6, "blue": 0.6}
    pin = _of(reqs, "updateSheetProperties")[0]
    assert pin["properties"] == {"sheetId": 900, "index": 0} and pin["fields"] == "index"
    hide = _of(reqs, "updateDimensionProperties")[0]
    assert hide["range"]["startIndex"] == 0 and hide["range"]["endIndex"] == 1
    assert hide["properties"] == {"hiddenByUser": True}


