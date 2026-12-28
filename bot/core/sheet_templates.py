"""Puzzle templates: ready-made sheets for recurring puzzle types (crossword,
acrostic, ...) that anyone can add to a puzzle (user, 2026-12-28;
docs/superpowers/specs/2026-12-28-puzzle-templates-design.md).

They are the visible tabs of one workbook, `template_spreadsheet` in
config.json; hiding a tab there takes it off the list. This module holds the
pure rules; PuzzleService (list_templates, add_template) does the I/O.
"""
from dataclasses import dataclass

# How long the list is remembered. A tab added to the workbook is offered
# within this time, without a Google read for every drawer that opens.
CACHE_SECONDS = 300


@dataclass(frozen=True)
class Template:
    """One tab of the template workbook."""
    page_id: str
    title: str


def offered(sheets) -> list[Template]:
    """The templates in a workbook's sheet list: its visible tabs, in tab order."""
    props = sorted((s["properties"] for s in sheets), key=lambda p: p.get("index", 0))
    return [Template(str(p.get("sheetId", 0)), p.get("title", "").strip())
            for p in props if not p.get("hidden")]


def matching(templates, wanted: str) -> list[Template]:
    """The templates *wanted* names: those called exactly that, else those whose
    name contains it. Case and spacing do not matter. Empty names none."""
    key = " ".join(wanted.casefold().split())
    if not key:
        return []
    named = [(" ".join(t.title.casefold().split()), t) for t in templates]
    return ([t for name, t in named if name == key]
            or [t for name, t in named if key in name])
