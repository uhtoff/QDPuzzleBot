"""Export the master spreadsheet template (config.master_spreadsheet) into the repo.

Every hunt spreadsheet, reference spreadsheet and per-puzzle file starts as a Drive
copy of the master. The bot builds all its tabs in code, so the master holds only
two things the bot cannot create: the REFERENCE tab and the spreadsheet's named
functions. This keeps a reviewable copy of both next to the code.

Writes, beside this script:
  master.xlsx           the whole template, as Google exports it to Excel
  named-functions.txt   every named function (an Excel defined name: LAMBDA(...)),
                        one per block, sorted by name, so a change shows as a diff
  reference.tsv         the REFERENCE tab's cells, formulas as typed (not values)

Limits: the Sheets API cannot read or write named functions, so the Excel export
is the only way to see them from code; it drops their descriptions and argument
help.

Re-importing (tested 2026-12-03: master.xlsx uploaded to Drive as a Google Sheet):
  * named functions come back as real, working named functions -- except any whose
    formula contains a line break, which are silently dropped (5 of 104 then:
    BFG_BRACKET_SPLIT, BFG_COMMON_LETTERS, BFG_LETTER_AND, BFG_PERIODIC,
    BFG_SCRABBLE_ITER). Keep named functions on one line in the master.
  * REFERENCE's array formulas come back wrapped in ARRAY_CONSTRAIN(ARRAYFORMULA(..))
    (34 rows then); rewrite them from reference.tsv to get the exact text back.

Read-only against Google. Run from anywhere with the repo's environment, against
the checkout that holds the real config.json and google_secrets.json:

    pipenv run python ops/sheet-template/export_master.py
"""
import csv
import io
import os
import sys
import zipfile
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def named_functions(xlsx: bytes) -> list[tuple[str, str]]:
    """(name, formula) for every workbook-level defined name, sorted by name."""
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        root = ElementTree.fromstring(z.read("xl/workbook.xml"))
    names = root.find(f"{MAIN_NS}definedNames")
    if names is None:
        return []
    return sorted((d.get("name") or "", d.text or "") for d in names)


def main() -> int:
    # bot.utils.config reads ./config.json and silently CREATES a default one
    # when it is missing; refuse rather than mint one and fail obscurely.
    os.chdir(REPO)
    for needed in ("config.json", "google_secrets.json"):
        if not os.path.isfile(needed):
            print(f"{needed} not found in {REPO}: run against the main checkout",
                  file=sys.stderr)
            return 1
    sys.path.insert(0, REPO)
    from bot.utils import config
    from bot.utils.gsheets import get_drive, get_sheet

    master = config.master_spreadsheet
    xlsx = get_drive().files().export(fileId=master, mimeType=XLSX_MIME).execute()
    with open(os.path.join(HERE, "master.xlsx"), "wb") as f:
        f.write(xlsx)

    functions = named_functions(xlsx)
    with open(os.path.join(HERE, "named-functions.txt"), "w", encoding="utf-8") as f:
        f.write(f"# {len(functions)} named functions in the master template, "
                "from its Excel export. Regenerate with export_master.py.\n")
        for name, formula in functions:
            f.write(f"\n{name}\n    ={formula}\n")

    values = get_sheet().values().get(
        spreadsheetId=master, range="REFERENCE",
        valueRenderOption="FORMULA").execute().get("values", [])
    with open(os.path.join(HERE, "reference.tsv"), "w", encoding="utf-8",
              newline="") as f:
        csv.writer(f, delimiter="\t", lineterminator="\n").writerows(values)

    print(f"master.xlsx ({len(xlsx)} bytes), {len(functions)} named functions, "
          f"REFERENCE {len(values)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
