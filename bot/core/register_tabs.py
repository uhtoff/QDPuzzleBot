"""Tabs people add by hand to a spreadsheet the bot shares between puzzles, and
matching them to the puzzle they belong to (user, 2026-12-27;
docs/superpowers/specs/2026-12-27-register-sheet-design.md).

In a puzzle's own file the tab poller lists such tabs by itself
(bot/core/file_tabs.py). In the hunt's spreadsheet, the solved one or a group's
file nobody but a person can say whose a tab is: `!register_sheet`, or Manage ->
Unregistered tabs. This module holds the pure rules; PuzzleService
(find_unregistered_tabs, register_tab) does the I/O.
"""
import re
from collections import defaultdict
from dataclasses import dataclass

from bot.core.sheet_location import SheetLocation, spreadsheet_for

# A puzzle's name shorter than this says nothing when it turns up in a title.
_MIN_NAME = 3


@dataclass(frozen=True)
class FoundTab:
    """A tab nobody has registered. *place*: its spreadsheet, in words.
    *puzzle_id*: the puzzle its title names, if it clearly names one."""
    spreadsheet_id: str
    page_id: str
    title: str
    place: str
    puzzle_id: "int | None" = None

    @property
    def url(self) -> "str | None":
        return SheetLocation(self.spreadsheet_id, self.page_id).url


@dataclass(frozen=True)
class Registered:
    """What register_tab did. *moved*: the tab was in another spreadsheet, so
    its link changed. *original_left*: the old copy could not be deleted."""
    sheet: object
    url: "str | None"
    moved: bool = False
    original_left: bool = False


def is_registered(solver_tab, tab_title, name) -> bool:
    """Is this extra sheet a tab someone REGISTERED, rather than one the poller
    listed from the puzzle's own file? A registered tab's title carries the
    puzzle's name and its own name does not; the poller names a sheet by its
    title. So a registered tab follows a rename and can be taken off the list."""
    return bool(solver_tab) and tab_title is not None and tab_title != name


def base_title(title: str, puzzle_names) -> str:
    """*title* without a trailing " (Puzzle)" that names one of *puzzle_names*,
    so putting a wrong match right leaves one name on the tab, not two."""
    for name in puzzle_names:
        suffix = f" ({name})"
        if title.endswith(suffix) and title[:-len(suffix)].strip():
            return title[:-len(suffix)]
    return title


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", (text or "").casefold()))


def suggest_puzzle(title: str, puzzles) -> "int | None":
    """The puzzle whose name appears, as whole words, in *title*: the longest
    such name, or None when none does or two puzzles share it. *puzzles*:
    (id, name) pairs."""
    padded = f" {_words(title)} "
    ids_of = defaultdict(list)
    for puzzle_id, name in puzzles:
        words = _words(name)
        if len(words) >= _MIN_NAME and f" {words} " in padded:
            ids_of[words].append(puzzle_id)
    if not ids_of:
        return None
    best = ids_of[max(ids_of, key=len)]
    return best[0] if len(best) == 1 else None


def known_pages(hunt, puzzles) -> "dict[str, set[str]]":
    """{spreadsheet id: the tab ids in it that are a puzzle's own tab or one of
    its extra sheets}. Per spreadsheet, because tab ids repeat between them."""
    known: "dict[str, set[str]]" = defaultdict(set)
    for puzzle in puzzles:
        for tab in (puzzle, *(puzzle.additional_sheets or [])):
            if tab.google_page_id:
                place = spreadsheet_for(tab, hunt.google_sheet_id, hunt.solved_sheet_id)
                known[place].add(str(tab.google_page_id))
    return known
