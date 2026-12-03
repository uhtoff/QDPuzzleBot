"""Shared helpers for export_master.py and restore_master.py (not run directly)."""
import io
import os
import re
import sys
import zipfile
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
GSHEET_MIME = "application/vnd.google-apps.spreadsheet"
MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def bootstrap() -> bool:
    """chdir to the repo root and put it on sys.path, so bot.utils.config reads the
    real config.json. That module silently CREATES a default config.json when none
    exists, so refuse (False) rather than mint one and fail obscurely."""
    os.chdir(REPO)
    for needed in ("config.json", "google_secrets.json"):
        if not os.path.isfile(needed):
            print(f"{needed} not found in {REPO}: run against the main checkout",
                  file=sys.stderr)
            return False
    sys.path.insert(0, REPO)
    return True


def named_functions(xlsx: bytes) -> list[tuple[str, str]]:
    """(name, formula) for every workbook-level defined name, sorted by name."""
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        root = ElementTree.fromstring(z.read("xl/workbook.xml"))
    names = root.find(f"{MAIN_NS}definedNames")
    if names is None:
        return []
    return sorted((d.get("name") or "", d.text or "") for d in names)


_DEFINED_NAME = re.compile(r"(<definedName\b[^>]*>)(.*?)(</definedName>)", re.S)
_LINE_BREAK = re.compile(r"\r\n|\r|\n|&#10;|&#13;|&#xA;|&#xD;", re.I)


def one_line_functions(xlsx: bytes) -> bytes:
    """The xlsx with every line break in a defined name's formula made a space.

    A Sheets import silently drops a named function whose formula contains a line
    break (tested 2026-12-03). Breaks in the master all sit between tokens, where
    a space means the same; one inside a string literal would change the string,
    so refuse that instead of guessing."""
    src = zipfile.ZipFile(io.BytesIO(xlsx))

    def fix(m):
        body = m.group(2)
        in_string = False
        for i, ch in enumerate(body):
            if ch == '"':
                in_string = not in_string
            elif in_string and _LINE_BREAK.match(body, i):
                raise ValueError(f"line break inside a string literal in {m.group(1)}")
        return m.group(1) + _LINE_BREAK.sub(" ", body) + m.group(3)

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/workbook.xml":
                data = _DEFINED_NAME.sub(fix, data.decode("utf-8")).encode("utf-8")
            dst.writestr(item, data)
    return out.getvalue()
