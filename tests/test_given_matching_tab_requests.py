"""GoogleSheets.ensure_matching_tab / write_matching_header_rows with a layout:
the hunt tab's batch is unchanged (a snapshot taken before the layout refactor),
and a puzzle's given-answers tab is built from GIVEN_LAYOUT and its Table names."""
import asyncio
from unittest.mock import MagicMock, patch

from bot.core.matching import GIVEN_LAYOUT
from tests.test_contribution_table_requests import _cog


def _run(coro_fn, tab_name="Meta Matching"):
    """Call coro_fn(cog) through a fake Sheets; return (result, batches, typed).
    batches: [(spreadsheet_id, requests)]; typed: [(spreadsheet_id, range, values)]."""
    cog = _cog()
    cog.get_spreadsheet_id = lambda: "LIVE"
    batches, typed = [], []

    async def fake(body, spreadsheet_id=None):
        batches.append((spreadsheet_id, body["requests"]))
        ids = iter(["TM", "TF"])
        return {"replies": [{"addTable": {"table": {"tableId": next(ids)}}}
                            if "addTable" in r else {} for r in body["requests"]]}

    async def fake_name(page_id, spreadsheet_id=None):
        return tab_name

    async def fake_typed(spreadsheet_id, a1_range, values):
        typed.append((spreadsheet_id, a1_range, values))

    cog.batch_update = fake
    cog.get_page_name_by_id = fake_name
    cog._values_update_user_entered = fake_typed
    result = asyncio.run(coro_fn(cog))
    return result, batches, typed


# --- Snapshot of the hunt tab (captured from the code BEFORE the layout refactor) ---
# Taken by calling the pre-change ensure_matching_tab(900) / write_matching_header_rows(900)
# through the fake below and pasting the output. Deliberately NOT derived from HUNT_LAYOUT:
# it proves the default (hunt) call sends exactly what it sent before.
# Changed on purpose 2026-12-27: the count, the warning and the grey rule know about metas'
# own answers, and the batch ends with the "Count meta answers" box.

HUNT_SNAPSHOT_RESULT = ('TM', 'TF')

HUNT_SNAPSHOT_BATCHES = [('LIVE',
      [{'updateSheetProperties': {'properties': {'sheetId': 900, 'index': 0}, 'fields': 'index'}},
       {'updateCells': {'rows': [{'values': [{'userEnteredValue': {'stringValue': 'key'}},
                                             {'userEnteredValue': {'stringValue': 'Meta'}},
                                             {'userEnteredValue': {'stringValue': 'Answer'}},
                                             {'userEnteredValue': {'stringValue': 'Assigned'}},
                                             {'userEnteredValue': {'stringValue': 'Unsolved'}},
                                             {'userEnteredValue': {'stringValue': 'Expected'}},
                                             {'userEnteredValue': {'stringValue': 'Need'}},
                                             {'userEnteredValue': {'stringValue': 'Notes'}}]}],
                        'fields': 'userEnteredValue',
                        'start': {'sheetId': 900, 'rowIndex': 3, 'columnIndex': 0}}},
       {'updateCells': {'rows': [{'values': [{'userEnteredValue': {'stringValue': 'key'}},
                                             {'userEnteredValue': {'stringValue': 'Puzzle'}},
                                             {'userEnteredValue': {'stringValue': 'Answer'}},
                                             {'userEnteredValue': {'stringValue': 'Length'}},
                                             {'userEnteredValue': {'stringValue': 'Assigned to'}},
                                             {'userEnteredValue': {'stringValue': 'Target of'}},
                                             {'userEnteredValue': {'stringValue': 'Notes'}}]}],
                        'fields': 'userEnteredValue',
                        'start': {'sheetId': 900, 'rowIndex': 6, 'columnIndex': 0}}},
       {'addTable': {'table': {'name': 'MatchingMetas',
                               'range': {'sheetId': 900,
                                         'startRowIndex': 3,
                                         'endRowIndex': 4,
                                         'startColumnIndex': 0,
                                         'endColumnIndex': 8}}}},
       {'addTable': {'table': {'name': 'MatchingFeeders',
                               'range': {'sheetId': 900,
                                         'startRowIndex': 6,
                                         'endRowIndex': 7,
                                         'startColumnIndex': 0,
                                         'endColumnIndex': 7}}}},
       {'updateDimensionProperties': {'range': {'sheetId': 900,
                                                'dimension': 'COLUMNS',
                                                'startIndex': 0,
                                                'endIndex': 1},
                                      'properties': {'hiddenByUser': True},
                                      'fields': 'hiddenByUser'}},
       {'addConditionalFormatRule': {'index': 0,
                                     'rule': {'ranges': [{'sheetId': 900,
                                                          'startRowIndex': 7,
                                                          'startColumnIndex': 0,
                                                          'endColumnIndex': 7}],
                                              'booleanRule': {'condition': {'type': 'CUSTOM_FORMULA',
                                                                            'values': [{'userEnteredValue': '=AND($E8<>"",OR($E8<>"Meta answer",$E$3<>TRUE))'}]},
                                                              'format': {'textFormat': {'italic': True,
                                                                                        'foregroundColorStyle': {'rgbColor': {'red': 0.6,
                                                                                                                              'green': 0.6,
                                                                                                                              'blue': 0.6}}}}}}}},
       {'updateCells': {'rows': [{'values': [{'userEnteredValue': {'stringValue': 'Count meta answers:'}},
                                             {'userEnteredValue': {'boolValue': True},
                                              'dataValidation': {'condition': {'type': 'BOOLEAN'}}}]}],
                        'fields': 'userEnteredValue,dataValidation',
                        'start': {'sheetId': 900, 'rowIndex': 2, 'columnIndex': 3}}}])]

HUNT_SNAPSHOT_TYPED = [('LIVE',
      "'Meta Matching'!B1:G2",
      [['Answers still needed:',
        '=SUMIFS(G3:G,A3:A,"m:*",G3:G,">0")',
        'Unassigned:',
        '=COUNTIFS(A3:A,"a:*",E3:E,"")+COUNTIFS(A3:A,"p:*",E3:E,"")'
        '+IF(E3=TRUE,COUNTIFS(A3:A,"a:*",E3:E,"Meta answer")+COUNTIFS(A3:A,"p:*",E3:E,"Meta answer"),0)',
        '',
        '=IFERROR(LET(h,(COUNTIFS(A3:A,"a:*",E3:E,"")+COUNTIFS(A3:A,"p:*",E3:E,""))-SUM(MAP(A3:A,B3:B,E3:E,LAMBDA(k,p,a,IF(REGEXMATCH(k&"","^[ap]:"),SUBTOTAL(103,p)*(a=""),0)))),IF(h>0,"⚠ '
        '"&h&" unassigned hidden by a filter - reapply it","")),"")'],
       ['To hide assigned rows: filter "Assigned to" by condition → Is empty (not by ticking '
        "Blanks). Add your own columns after Notes, never between the bot's columns.",
        '',
        '',
        '',
        '',
        '']])]


def test_hunt_layout_batch_is_unchanged():
    result, batches, typed = _run(lambda c: c.ensure_matching_tab(900))
    assert result == HUNT_SNAPSHOT_RESULT
    assert batches == HUNT_SNAPSHOT_BATCHES
    assert typed == HUNT_SNAPSHOT_TYPED


# --- !rebuild_matching on a hunt tab: rows 1-2, the tick box, the grey rule -----

GREY = {"textFormat": {"italic": True}}


def _grey(formula, start=7):
    return {"ranges": [{"sheetId": 900, "startRowIndex": start, "startColumnIndex": 0,
                        "endColumnIndex": 7}],
            "booleanRule": {"condition": {"type": "CUSTOM_FORMULA",
                                          "values": [{"userEnteredValue": formula}]},
                            "format": GREY}}


def _rebuild(sheet):
    """write_matching_header_rows on a tab that reads back as *sheet*. As Google
    does (probed live 2026-12-27), a read limited to some cells leaves out every
    rule that does not touch them, and one without `ranges` covers every tab."""
    api = MagicMock()

    def get(**kw):
        if kw.get("ranges"):
            assert kw["ranges"] == ["'Meta Matching'!E3"]
            got = [{k: v for k, v in sheet.items() if k != "conditionalFormats"}]
        else:
            assert "data" not in kw["fields"]          # never the whole grid
            got = [{"properties": {"sheetId": 1}, "conditionalFormats": [_grey('=$E9<>""')]},
                   {"properties": {"sheetId": 900},
                    "conditionalFormats": sheet.get("conditionalFormats", [])}]
        return MagicMock(**{"execute.return_value": {"sheets": got}})
    api.get.side_effect = get
    async def execute(req, on_retry=None):        # the real one reads the Google key file
        return req.execute()

    with patch("bot.cogs.puzzles_gsheet.get_sheet", return_value=api), \
            patch("bot.cogs.puzzles_gsheet.execute_with_retry", new=execute):
        _, batches, typed = _run(lambda c: c.write_matching_header_rows(900))
    assert typed == HUNT_SNAPSHOT_TYPED
    [(spreadsheet_id, reqs)] = batches
    assert spreadsheet_id == "LIVE"
    return reqs


def _box(value):
    return {"data": [{"rowData": [{"values": [{"effectiveValue": {"boolValue": value}}]}]}]}


def _ticked(reqs):
    [cells] = _of(reqs, "updateCells")
    return cells["rows"][0]["values"][1]["userEnteredValue"]["boolValue"]


def test_rebuild_adds_the_box_and_updates_the_grey_rule_where_it_now_is():
    solvers = _grey('=$B8="FIRE"')
    # Four metas were added above, so the bot's rule has moved from row 8 to 12.
    reqs = _rebuild({"data": [{}], "conditionalFormats": [solvers, _grey('=$E12<>""', 11)]})
    assert _ticked(reqs) is True
    [update] = _of(reqs, "updateConditionalFormatRule")
    assert update == {"sheetId": 900, "index": 1, "rule": _grey(
        '=AND($E12<>"",OR($E12<>"Meta answer",$E$3<>TRUE))', 11)}


def test_rebuild_keeps_the_box_as_it_was_left():
    assert _ticked(_rebuild(_box(False))) is False
    assert _ticked(_rebuild(_box(True))) is True


def test_a_second_rebuild_leaves_the_grey_rule_alone_and_never_adds_one():
    done = _rebuild({**_box(False), "conditionalFormats": [
        _grey('=AND($E12<>"",OR($E12<>"Meta answer",$E$3<>TRUE))', 11)]})
    assert [next(iter(r)) for r in done] == ["updateCells"]
    assert [next(iter(r)) for r in _rebuild(_box(True))] == ["updateCells"]


# --- A puzzle's given-answers tab ---------------------------------------------

def _of(reqs, kind):
    return [r[kind] for r in reqs if kind in r]


def _header_cells(reqs, row):
    [cells] = [c for c in _of(reqs, "updateCells") if c["start"]["rowIndex"] == row]
    return [v["userEnteredValue"]["stringValue"] for v in cells["rows"][0]["values"]]


def _given():
    return _run(lambda c: c.ensure_matching_tab(
        900, "SS", layout=GIVEN_LAYOUT,
        upper_name="GivenMinis 900", lower_name="GivenAnswers 900"),
        tab_name="Matching (Soup Test)")


def test_given_layout_batch():
    result, batches, typed = _given()
    [(spreadsheet_id, reqs)] = batches
    assert spreadsheet_id == "SS"
    assert result == ("TM", "TF")
    # Not pinned first: no index move at all.
    assert _of(reqs, "updateSheetProperties") == []
    assert _header_cells(reqs, 3) == ["key", "Mini", "Answer", "Assigned", "Expected",
                                      "Need", "Notes"]
    assert _header_cells(reqs, 6) == ["key", "Given answer", "Length", "Assigned to", "Notes"]
    upper, lower = [t["table"] for t in _of(reqs, "addTable")]
    assert (upper["name"], lower["name"]) == ("GivenMinis 900", "GivenAnswers 900")
    assert upper["range"] == {"sheetId": 900, "startRowIndex": 3, "endRowIndex": 4,
                              "startColumnIndex": 0, "endColumnIndex": 7}
    assert lower["range"] == {"sheetId": 900, "startRowIndex": 6, "endRowIndex": 7,
                              "startColumnIndex": 0, "endColumnIndex": 5}
    rule = _of(reqs, "addConditionalFormatRule")[0]["rule"]
    assert rule["booleanRule"]["condition"]["values"] == [{"userEnteredValue": '=$D8<>""'}]
    assert (rule["ranges"][0]["startRowIndex"], rule["ranges"][0]["endColumnIndex"]) == (7, 5)
    [hide] = _of(reqs, "updateDimensionProperties")
    assert (hide["range"]["startIndex"], hide["range"]["endIndex"]) == (0, 1)
    assert typed == [("SS", "'Matching (Soup Test)'!B1:G2", GIVEN_LAYOUT.header_rows())]


def test_given_header_rows_rewrite_takes_the_layout():
    _, batches, typed = _run(lambda c: c.write_matching_header_rows(
        900, "SS", layout=GIVEN_LAYOUT), tab_name="Matching (Soup Test)")
    assert batches == []
    assert typed == [("SS", "'Matching (Soup Test)'!B1:G2", GIVEN_LAYOUT.header_rows())]
    assert typed[0][2][0][2] == "Unplaced:"
