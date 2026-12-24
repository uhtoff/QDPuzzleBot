"""One place that answers "where does this sheet live?".

Pure: no Discord or Google imports. A location is a spreadsheet id plus a page
(tab) id; ``url`` is the full link form, built only here.
"""
from dataclasses import dataclass

from bot.utils.urls import spreadsheet_url


@dataclass(frozen=True)
class SheetLocation:
    spreadsheet_id: str
    page_id: str | int | None

    @property
    def url(self) -> str | None:
        """Full URL, or None when the spreadsheet or page is unknown."""
        if not self.spreadsheet_id or self.page_id is None or self.page_id == "":
            return None
        return spreadsheet_url(self.spreadsheet_id, self.page_id)


def spreadsheet_link(spreadsheet_id) -> str | None:
    """Link to a whole spreadsheet (no page), or None when there is no id."""
    return spreadsheet_url(spreadsheet_id) if spreadsheet_id else None


def drive_folder_link(folder_id) -> str | None:
    """Link to a Drive folder (a files-mode hunt's), or None when there is no id."""
    return f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else None


def spreadsheet_for(obj, live_id: str, solved_id: str) -> str:
    """The location rule: the spreadsheet an object's sheet lives in.

    Its own ``google_sheet_id`` wins (files mode); else the solved spreadsheet
    iff ``on_solved_sheet`` is set and the solved id is non-empty; else live.
    A hunt with no solved sheet has solved_id == "" -- fall back to the live
    spreadsheet rather than build a '/d//' dead link (M15).
    """
    if obj.google_sheet_id:
        return obj.google_sheet_id
    if obj.on_solved_sheet and solved_id:
        return solved_id
    return live_id


# --- Questions asked of a puzzle's FILE (sheet engine stage 2) -----------------
#
# A hunt's sheet mode is only the DEFAULT for where a new sheet goes. How one
# puzzle's sheet behaves -- what solving does to it, how a browser tab is
# matched to it, how reconcile checks it -- is decided by the file its tab is
# in, so a hunt can hold both kinds (docs/superpowers/specs/
# 2026-12-24-sheet-engine-design.md). Ask these; do not test hunt.sheet_mode.

# The kinds of spreadsheet (sheet_files.kind).
FILE_HUNT, FILE_SOLVED, FILE_OWN, FILE_GROUP = "hunt", "solved", "own", "group"


def new_sheets_get_own_file(hunt) -> bool:
    """The mode's default: does a NEW puzzle here get a file of its own (a
    files hunt), rather than a tab in the hunt's spreadsheet? The one question
    that is the hunt's to answer."""
    return hunt is not None and getattr(hunt, "sheet_mode", "tabs") == "files"


def in_own_file(hunt, puzzle) -> bool:
    """Is *puzzle*'s sheet in a file that is not the hunt's spreadsheet: its
    own, its parent's (a mini), or a group's? True whenever it names one
    (google_sheet_id), in any mode. A puzzle with no sheet at all (no file id,
    no tab) is treated as what a new puzzle would be, so a failed file copy in
    a files hunt is still seen as a missing FILE."""
    if getattr(puzzle, "google_sheet_id", ""):
        return True
    return new_sheets_get_own_file(hunt) and not getattr(puzzle, "google_page_id", "")


def file_kind(hunt, puzzle, recorded: "str | None" = None) -> str:
    """The kind of spreadsheet *puzzle*'s tab is in. *recorded* is the file's
    sheet_files.kind when the caller has looked it up (SheetFilesDb.kind_of):
    only that can tell a group's file from a puzzle's own, so without it a
    named file reads as 'own'."""
    if getattr(puzzle, "google_sheet_id", ""):
        return FILE_GROUP if recorded == FILE_GROUP else FILE_OWN
    if getattr(puzzle, "on_solved_sheet", False) and getattr(hunt, "solved_sheet_id", ""):
        return FILE_SOLVED
    return FILE_HUNT


def lookup_sheet_mode(kind: str) -> str:
    """The `sheet_mode` the chat extension is told for ONE puzzle: "files" when
    its spreadsheet holds only that puzzle (match a browser tab on the
    spreadsheet alone), "tabs" when it shares one (match on the spreadsheet and
    the tab). The extension picks its fold and Close solved rule from this, so a
    hunt with both kinds needs no extension change."""
    return "files" if kind == FILE_OWN else "tabs"


def puzzle_location(hunt, puzzle) -> SheetLocation:
    return SheetLocation(
        spreadsheet_for(puzzle, hunt.google_sheet_id, hunt.solved_sheet_id), puzzle.google_page_id)


def additional_sheet_location(hunt, sheet) -> SheetLocation:
    """An extra sheet uses its OWN on_solved_sheet, not its puzzle's."""
    return SheetLocation(
        spreadsheet_for(sheet, hunt.google_sheet_id, hunt.solved_sheet_id), sheet.google_page_id)


def hunt_sheet_location(hunt, page_id) -> SheetLocation:
    """A hunt's own working sheet is always on the hunt's main spreadsheet."""
    return SheetLocation(hunt.google_sheet_id, page_id)


@dataclass(frozen=True)
class Link:
    """A table cell's text plus an optional link target.

    ``uri=None`` renders as plain text. Never used as a row key.
    """
    text: str
    uri: str | None
