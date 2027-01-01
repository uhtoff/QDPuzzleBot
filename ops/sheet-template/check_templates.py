"""Check the puzzle-template workbook after a change to it (spec
2026-12-28-puzzle-templates-design.md, rule 5).

    pipenv run python ops/sheet-template/check_templates.py [--id WORKBOOK_ID]

Copies every VISIBLE tab into a blank throwaway spreadsheet, as the bot will,
and compares each copy with its original. Hidden tabs (examples, notes) are not
offered, so they are not checked. Exits 1 if anything is wrong. The workbook
itself is only read; the throwaway is deleted at the end. Default workbook:
template_spreadsheet in config.json.
"""
import argparse
import json
import re
import sys

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
ERROR = re.compile(r"^#(REF!|NAME\?|VALUE!|N/A|ERROR!|DIV/0!|NUM!|NULL!)")


def run(request):
    return request.execute(num_retries=5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--id", help="the workbook (default: template_spreadsheet in config.json)")
    args = parser.parse_args()
    if not args.id:
        with open("config.json") as f:
            args.id = json.load(f).get("template_spreadsheet")
        if not args.id:
            parser.error("no --id, and config.json has no template_spreadsheet")

    creds = Credentials.from_service_account_file("google_secrets.json", scopes=SCOPES)
    sheets = build("sheets", "v4", credentials=creds, cache_discovery=False).spreadsheets()
    drive = build("drive", "v3", credentials=creds, cache_discovery=False).files()

    def cells(book, title, render):
        name = title.replace("'", "''")
        got = run(sheets.values().get(spreadsheetId=book, range=f"'{name}'", valueRenderOption=render))
        return got.get("values", [])

    tabs = [s["properties"] for s in run(sheets.get(
        spreadsheetId=args.id, fields="sheets.properties"))["sheets"]]
    bad = 0
    scratch = run(sheets.create(body={"properties": {"title": "Throwaway: template check"}},
                                fields="spreadsheetId"))["spreadsheetId"]
    try:
        for tab in (t for t in tabs if not t.get("hidden")):
            copy = run(sheets.sheets().copyTo(
                spreadsheetId=args.id, sheetId=tab["sheetId"],
                body={"destinationSpreadsheetId": scratch}))["title"]
            formulas = [c for row in cells(scratch, copy, "FORMULA") for c in row
                        if str(c).startswith("=")]
            values = cells(scratch, copy, "FORMATTED_VALUE")
            wrong = []
            # A blank template can look right with a broken formula behind it.
            if any("#REF!" in f for f in formulas):
                wrong.append("a formula lost a reference (does it use a custom named function?)")
            errors = sorted({str(c) for row in values for c in row if ERROR.match(str(c))})
            if errors:
                wrong.append(f"shows {', '.join(errors)}")
            if values != cells(args.id, tab["title"], "FORMATTED_VALUE"):
                wrong.append("its values differ from the original's")
            bad += bool(wrong)
            print(f"{'WRONG' if wrong else 'ok':5}  {tab['title']}{': ' if wrong else ''}{'; '.join(wrong)}")
    finally:
        run(drive.delete(fileId=scratch))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
