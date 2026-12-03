"""Export the master spreadsheet template (or any copy of it) for review and backup.

Every hunt spreadsheet, reference spreadsheet and per-puzzle file starts as a Drive
copy of the master (config.master_spreadsheet). The bot builds all its tabs in
code, so the master holds only what the bot cannot create: the REFERENCE tab and
the spreadsheet's named functions. The bot keeps COPYING the live master, not
importing this export, because a copy keeps the functions' descriptions and
argument help (solvers rely on them) and an export/import loses them.

Writes three files (beside this script unless --out says otherwise):
  master.xlsx           the whole template, as Google exports it to Excel
  named-functions.txt   every named function (an Excel defined name: LAMBDA(...)),
                        sorted by name; formula lines indented, so a change is a diff
  reference.tsv         the REFERENCE tab's cells, formulas as typed (not values)

Read-only against Google. Run with the repo's environment, against the checkout
holding the real config.json and google_secrets.json:

    pipenv run python ops/sheet-template/export_master.py

Reviewing an edit made on a shared COPY of the master, before it goes live:

    pipenv run python ops/sheet-template/export_master.py --id <copy's id> --out /tmp/cand
    diff ops/sheet-template/named-functions.txt /tmp/cand/named-functions.txt
    diff ops/sheet-template/reference.tsv /tmp/cand/reference.tsv

The export cannot see descriptions or argument help, so check changed help text in
Sheets (Data > Named functions). To put a reviewed copy live, point
master_spreadsheet at it in test's and live's config.json (a copy kept the
descriptions), then re-run this with no arguments and commit the result.

Disaster recovery from these files (descriptions lost): restore_master.py.
"""
import argparse
import csv
import os
import sys

from template_io import HERE, XLSX_MIME, bootstrap, named_functions


def write_named_functions(path: str, functions) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# {len(functions)} named functions, from the template's Excel export. "
                "Regenerate with export_master.py.\n")
        for name, formula in functions:
            body = formula.replace("\r\n", "\n").replace("\r", "\n")
            f.write(f"\n{name}\n" + "\n".join("    " + line for line in
                                                ("=" + body).split("\n")) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--id", help="spreadsheet to export (default: the master)")
    parser.add_argument("--out", default=HERE, help="directory to write into")
    args = parser.parse_args()
    out = os.path.abspath(args.out)
    if not bootstrap():
        return 1
    from bot.utils import config
    from bot.utils.gsheets import get_drive, get_sheet

    sheet_id = args.id or config.master_spreadsheet
    os.makedirs(out, exist_ok=True)
    xlsx = get_drive().files().export(fileId=sheet_id, mimeType=XLSX_MIME).execute()
    with open(os.path.join(out, "master.xlsx"), "wb") as f:
        f.write(xlsx)

    functions = named_functions(xlsx)
    write_named_functions(os.path.join(out, "named-functions.txt"), functions)

    values = get_sheet().values().get(
        spreadsheetId=sheet_id, range="REFERENCE",
        valueRenderOption="FORMULA").execute().get("values", [])
    with open(os.path.join(out, "reference.tsv"), "w", encoding="utf-8",
              newline="") as f:
        csv.writer(f, delimiter="\t", lineterminator="\n").writerows(values)

    print(f"{out}: master.xlsx ({len(xlsx)} bytes), {len(functions)} named "
          f"functions, REFERENCE {len(values)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
