"""Rebuild the master sheet template from the export in this folder. DISASTER
RECOVERY ONLY: the result has every named function working but NONE of their
descriptions or argument help (the Excel export never had them). While the real
master exists, keep using it -- or a Drive copy of it, which keeps the help.

What it does. Tested 2026-12-03 against the 104-function master: the restored
REFERENCE matched the live one cell for cell (formulas, raw and displayed values).
  1. uploads master.xlsx to Drive as a new Google Sheet, with every line break in
     a named function's formula made a space first (Sheets silently drops a named
     function with a line break in its formula -- 5 of 104 were lost that way);
  2. lets the sheet fetch external URLs, as the master does (without it every
     IMAGE() cell, and COUNTRY_MAP/COUNTRY_FLAG, shows #REF!);
  3. rewrites REFERENCE's values from reference.tsv in one pass: the import wraps
     array formulas in ARRAY_CONSTRAIN(ARRAYFORMULA(...)) and pastes their results
     into the cells beside them, which blocks the real formula's spill;
  4. checks every named function in the export resolves in the new sheet, on a
     temporary tab it then deletes, and fails loudly if any is missing.

The new sheet is owned by the bot's service account. --share-with gives an
account edit access so you can open it. To make it the master, set
master_spreadsheet to its id in test's and live's config.json.

    pipenv run python ops/sheet-template/restore_master.py --share-with you@example.com
"""
import argparse
import csv
import datetime
import io
import os
import sys
import time

from template_io import (GSHEET_MIME, HERE, XLSX_MIME, bootstrap, named_functions,
                         one_line_functions)

PROBE_TAB = "restore check (safe to delete)"


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--from", dest="src", default=HERE,
                        help="folder holding master.xlsx and reference.tsv")
    parser.add_argument("--name", default=None, help="name of the new spreadsheet")
    parser.add_argument("--share-with", default=None,
                        help="Google account to give edit access")
    args = parser.parse_args()
    src = os.path.abspath(args.src)
    if not bootstrap():
        return 1
    from googleapiclient.http import MediaIoBaseUpload
    from bot.utils.gsheets import get_drive, get_sheet
    drive, sheets = get_drive(), get_sheet()

    with open(os.path.join(src, "master.xlsx"), "rb") as f:
        xlsx = one_line_functions(f.read())
    with open(os.path.join(src, "reference.tsv"), encoding="utf-8", newline="") as f:
        want = list(csv.reader(f, delimiter="\t"))
    names = [n for n, _ in named_functions(xlsx)]

    name = args.name or f"Master template (restored {datetime.date.today()})"
    new_id = drive.files().create(
        body={"name": name, "mimeType": GSHEET_MIME},
        media_body=MediaIoBaseUpload(io.BytesIO(xlsx), mimetype=XLSX_MIME),
        fields="id").execute()["id"]
    print(f"imported {name!r}: {new_id}")

    # 2. REFERENCE back to the export. The import wraps array formulas in
    # ARRAY_CONSTRAIN(ARRAYFORMULA(...)) AND pastes their spilled results as typed
    # values beside them, which block the unwrapped formula's spill (#REF!).
    # Clearing those cells and re-entering formulas cell by cell did NOT recover
    # every spill (MAKE_CROSSWORD stayed #REF!), so REFERENCE's values are rewritten
    # in ONE updateCells over the whole used area (formatting untouched): a cell
    # blank in the export is cleared; a formula comes from the export; anything
    # else keeps the import's own value, so numbers stay numbers and a text cell
    # that reads like a formula (the examples column) stays text.
    meta = sheets.get(spreadsheetId=new_id, ranges=["REFERENCE"], includeGridData=True,
                      fields="sheets(properties.sheetId,"
                             "data.rowData.values.userEnteredValue)").execute()
    ref_sheet = meta["sheets"][0]
    rows = ref_sheet["data"][0].get("rowData", [])
    height = max(len(rows), len(want))
    width = max([len(r.get("values", [])) for r in rows] + [len(r) for r in want] + [1])
    out, cleared, formulas = [], 0, 0
    for r in range(height):
        have = rows[r].get("values", []) if r < len(rows) else []
        want_row = want[r] if r < len(want) else []
        cells = []
        for c in range(width):
            entered = have[c].get("userEnteredValue") if c < len(have) else None
            text = want_row[c] if c < len(want_row) else ""
            if text == "":
                cleared += entered is not None
                cells.append({})
            elif text.startswith("=") and (entered or {}).get("stringValue") != text:
                formulas += 1
                cells.append({"userEnteredValue": {"formulaValue": text}})
            elif entered is not None:
                cells.append({"userEnteredValue": entered})
            else:   # the import lost a plain value: put it back as text
                cells.append({"userEnteredValue": {"stringValue": text}})
        out.append({"values": cells})
    # A fresh import may not fetch external URLs, so REFERENCE's IMAGE() cells
    # (and named functions built on IMAGE, e.g. COUNTRY_MAP) show #REF!. The
    # master allows it, as does every puzzle file the bot makes.
    sheets.batchUpdate(spreadsheetId=new_id, body={"requests": [
        {"updateSpreadsheetProperties": {
            "properties": {"importFunctionsExternalUrlAccessAllowed": True},
            "fields": "importFunctionsExternalUrlAccessAllowed"}},
        {"updateCells": {
            "rows": out, "fields": "userEnteredValue",
            "start": {"sheetId": ref_sheet["properties"]["sheetId"],
                      "rowIndex": 0, "columnIndex": 0}}},
    ]}).execute()
    print(f"REFERENCE: rewritten in one pass ({cleared} pasted spill cells cleared, "
          f"{formulas} formulas entered)")

    # 3. Every named function resolves (ERROR.TYPE 5 is #NAME?, an unknown function).
    probe = sheets.batchUpdate(spreadsheetId=new_id, body={"requests": [
        {"addSheet": {"properties": {"title": PROBE_TAB}}}]}).execute()
    probe_id = probe["replies"][0]["addSheet"]["properties"]["sheetId"]
    sheets.values().update(
        spreadsheetId=new_id, range=f"'{PROBE_TAB}'!A1", valueInputOption="USER_ENTERED",
        body={"values": [[f"=IFERROR(ERROR.TYPE({n}()),0)"] for n in names]}).execute()
    time.sleep(3)
    results = sheets.values().get(
        spreadsheetId=new_id, range=f"'{PROBE_TAB}'!A1:A{len(names)}").execute().get("values", [])
    missing = [n for n, row in zip(names, results) if row and row[0] == "5"]
    sheets.batchUpdate(spreadsheetId=new_id, body={"requests": [
        {"deleteSheet": {"sheetId": probe_id}}]}).execute()

    if args.share_with:
        drive.permissions().create(fileId=new_id, sendNotificationEmail=False, body={
            "type": "user", "role": "writer", "emailAddress": args.share_with}).execute()
        print(f"shared with {args.share_with} (edit)")
    print(f"https://docs.google.com/spreadsheets/d/{new_id}/edit")
    if missing or len(results) < len(names):
        print(f"FAILED: {len(missing)} named functions missing: {missing}"
              f" (checked {len(results)} of {len(names)})", file=sys.stderr)
        return 2
    print(f"all {len(names)} named functions resolve; descriptions and argument "
          "help are NOT restored")
    return 0


if __name__ == "__main__":
    sys.exit(main())
