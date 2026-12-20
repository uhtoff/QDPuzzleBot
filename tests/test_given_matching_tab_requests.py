"""GoogleSheets.ensure_matching_tab / write_matching_header_rows with a layout:
the hunt tab's batch is unchanged (a snapshot taken before the layout refactor),
and a puzzle's given-answers tab is built from GIVEN_LAYOUT and its Table names."""
import asyncio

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
                                                                            'values': [{'userEnteredValue': '=$E8<>""'}]},
                                                              'format': {'textFormat': {'italic': True,
                                                                                        'foregroundColorStyle': {'rgbColor': {'red': 0.6,
                                                                                                                              'green': 0.6,
                                                                                                                              'blue': 0.6}}}}}}}}])]

HUNT_SNAPSHOT_TYPED = [('LIVE',
      "'Meta Matching'!B1:G2",
      [['Answers still needed:',
        '=SUMIFS(G3:G,A3:A,"m:*",G3:G,">0")',
        'Unassigned:',
        '=COUNTIFS(A3:A,"a:*",E3:E,"")+COUNTIFS(A3:A,"p:*",E3:E,"")',
        '',
        '=IFERROR(LET(h,E1-SUM(MAP(A3:A,B3:B,E3:E,LAMBDA(k,p,a,IF(REGEXMATCH(k&"","^[ap]:"),SUBTOTAL(103,p)*(a=""),0)))),IF(h>0,"⚠ '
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


def test_hunt_header_rows_rewrite_is_unchanged():
    # !rebuild_matching calls write_matching_header_rows on its own.
    _, batches, typed = _run(lambda c: c.write_matching_header_rows(900))
    assert batches == [] and typed == HUNT_SNAPSHOT_TYPED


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
