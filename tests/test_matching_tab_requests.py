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
    # Seven columns: "Target of" joined before Notes (ruling 1c, 2026-12-11).
    assert feeders["range"] == {"sheetId": 900, "startRowIndex": 6, "endRowIndex": 7,
                                "startColumnIndex": 0, "endColumnIndex": 7}
    # No columnProperties: they make Sheets pad the Table and shift the header
    # names right (live, 2026-11-29). Names come from the header cells.
    assert "columnProperties" not in metas and "columnProperties" not in feeders


def test_header_rows_written_before_tables():
    _, reqs = _run()
    kinds = [next(iter(r)) for r in reqs]
    first_table = kinds.index("addTable")
    headers = {}
    for i, r in enumerate(reqs):
        # Row 3 (index 2) is the tick box, outside both Tables, so its place does not matter.
        if "updateCells" in r and r["updateCells"]["start"]["rowIndex"] not in (0, 2):
            assert i < first_table
            st = r["updateCells"]["start"]
            headers[st["rowIndex"]] = [v["userEnteredValue"]["stringValue"]
                                       for v in r["updateCells"]["rows"][0]["values"]
                                       if "stringValue" in v.get("userEnteredValue", {})]
    assert headers[3] == ["key", "Meta", "Answer", "Assigned", "Unsolved", "Expected",
                          "Need", "Notes"]
    # "Target of" sits before Notes on every tab made from now on (ruling 1c, 2026-12-11).
    assert headers[6] == ["key", "Puzzle", "Answer", "Length", "Assigned to", "Target of",
                          "Notes"]


def test_rows_1_and_2_typed_after_the_tables_exist():
    # USER_ENTERED values write after the creation batch. The formulas count rows
    # by their hidden key, never by Table reference: a typed Table reference is
    # frozen to the data range, which is #REF! while a Table is empty (live).
    _, reqs = _run()
    assert not any("updateCells" in r and r["updateCells"]["start"]["rowIndex"] in (0, 1)
                   for r in reqs)
    [(a1, values, batches_before)] = _run.typed
    assert batches_before == 1
    assert a1 == "'Meta Matching'!B1:G2"
    assert values[0] == [
        "Answers still needed:", '=SUMIFS(G3:G,A3:A,"m:*",G3:G,">0")',
        "Unassigned:", '=COUNTIFS(A3:A,"a:*",E3:E,"")+COUNTIFS(A3:A,"p:*",E3:E,"")'
        '+IF(E3=TRUE,COUNTIFS(A3:A,"a:*",E3:E,"Meta answer")+COUNTIFS(A3:A,"p:*",E3:E,"Meta answer"),0)',
        "",
        '=IFERROR(LET(h,(COUNTIFS(A3:A,"a:*",E3:E,"")+COUNTIFS(A3:A,"p:*",E3:E,""))-SUM('
        'MAP(A3:A,B3:B,E3:E,LAMBDA(k,p,a,'
        'IF(REGEXMATCH(k&"","^[ap]:"),SUBTOTAL(103,p)*(a=""),0)))),'
        'IF(h>0,"⚠ "&h&" unassigned hidden by a filter - reapply it","")),"")']
    assert values[1][0].endswith("Add your own columns after Notes, never between the bot's columns.")
    flat = "".join(values[0])
    assert "Matching" not in flat and "OFFSET" not in flat


def test_conditional_rule_tab_pin_and_hidden_key_column():
    _, reqs = _run()
    rule = _of(reqs, "addConditionalFormatRule")[0]["rule"]
    assert rule["booleanRule"]["condition"] == {
        "type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": 
            '=AND($E8<>"",OR($E8<>"Meta answer",$E$3<>TRUE))'}]}
    rng = rule["ranges"][0]
    # The whole table's width, as before: seven columns now, still keyed on E.
    assert (rng["startRowIndex"], rng["startColumnIndex"], rng["endColumnIndex"]) == (7, 0, 7)
    assert "endRowIndex" not in rng
    fmt = rule["booleanRule"]["format"]["textFormat"]
    assert fmt["italic"] is True
    assert fmt["foregroundColorStyle"]["rgbColor"] == {"red": 0.6, "green": 0.6, "blue": 0.6}
    pin = _of(reqs, "updateSheetProperties")[0]
    assert pin["properties"] == {"sheetId": 900, "index": 0} and pin["fields"] == "index"
    hide = _of(reqs, "updateDimensionProperties")[0]
    assert hide["range"]["startIndex"] == 0 and hide["range"]["endIndex"] == 1
    assert hide["properties"] == {"hiddenByUser": True}
