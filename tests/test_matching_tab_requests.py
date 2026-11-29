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
    result = asyncio.run(cog.ensure_matching_tab(900))
    assert len(calls) == 1
    return result, calls[0]["requests"]


def _of(reqs, kind):
    return [r[kind] for r in reqs if kind in r]


def test_returns_table_ids_in_request_order_metas_first():
    (metas, feeders), _ = _run()
    assert (metas, feeders) == ("TM", "TF")


def test_two_tables_with_names_headers_ranges_and_types():
    _, reqs = _run()
    metas, feeders = [t["table"] for t in _of(reqs, "addTable")]
    assert metas["name"] == "MatchingMetas" and feeders["name"] == "MatchingFeeders"
    assert metas["range"] == {"sheetId": 900, "startRowIndex": 3, "endRowIndex": 4,
                              "startColumnIndex": 0, "endColumnIndex": 8}
    assert feeders["range"] == {"sheetId": 900, "startRowIndex": 6, "endRowIndex": 7,
                                "startColumnIndex": 0, "endColumnIndex": 6}
    assert [(c["columnName"], c["columnType"]) for c in metas["columnProperties"]] == [
        ("key", "TEXT"), ("Meta", "TEXT"), ("Answer", "TEXT"), ("Assigned", "DOUBLE"),
        ("Unsolved", "DOUBLE"), ("Expected", "TEXT"), ("Need", "DOUBLE"), ("Notes", "TEXT")]
    assert [(c["columnName"], c["columnType"]) for c in feeders["columnProperties"]] == [
        ("key", "TEXT"), ("Puzzle", "TEXT"), ("Answer", "TEXT"), ("Length", "DOUBLE"),
        ("Assigned to", "TEXT"), ("Notes", "TEXT")]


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


def test_formulas_verbatim_as_formula_values():
    _, reqs = _run()
    row0 = next(r["updateCells"] for r in reqs
                if "updateCells" in r and r["updateCells"]["start"]["rowIndex"] == 0)
    assert row0["start"]["columnIndex"] == 1
    v = [c.get("userEnteredValue") for c in row0["rows"][0]["values"]]
    assert v[0] == {"stringValue": "Answers still needed:"}
    assert v[1] == {"formulaValue": '=IFERROR(SUMIF(MatchingMetas[Need],">0"),0)'}
    assert v[2] == {"stringValue": "Unassigned:"}
    assert v[3] == {"formulaValue":
        '=IFERROR(COUNTIFS(MatchingFeeders[Puzzle],"<>",MatchingFeeders[Assigned to],""),0)'}
    assert v[5] == {"formulaValue":
        '=IFERROR(LET(h, E1 - SUM(MAP(MatchingFeeders[Puzzle], MatchingFeeders[Assigned to], '
        'LAMBDA(p,a, SUBTOTAL(103,p)*(a="")))), '
        'IF(h>0, "⚠ "&h&" unassigned hidden by a filter - reapply it", "")),"")'}
    assert "OFFSET" not in v[5]["formulaValue"]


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


def test_row_one_formulas_come_after_both_add_table_requests():
    _, reqs = _run()
    kinds = [next(iter(r)) for r in reqs]
    last_table = max(i for i, k in enumerate(kinds) if k == "addTable")
    row0 = next(i for i, r in enumerate(reqs)
                if "updateCells" in r and r["updateCells"]["start"]["rowIndex"] == 0)
    assert row0 > last_table
