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
# Not a kind of file a puzzle can be in: what a sheet_moves row's from_kind says
# once the group's file the tab left has been RETIRED (its group deleted, and
# nothing of any puzzle's left in it). The worker then takes the whole file,
# to the bin, when the last note's hour is up. Unlike FILE_OWN, an old address
# in it is still matched on spreadsheet AND tab, and the file is never reused
# as a puzzle's own.
FILE_RETIRED = "retired"


# The sheet modes (hunts.sheet_mode). A mode is only a set of DEFAULTS for what
# happens next in a hunt; the questions below are the whole of what it decides.
MODE_TABS, MODE_FILES, MODE_GROUPS = "tabs", "files", "groups"
SHEET_MODES = (MODE_TABS, MODE_FILES, MODE_GROUPS)
# What a NEW hunt gets when nobody says, on every way of making one.
DEFAULT_SHEET_MODE = MODE_GROUPS


def mode_uses_folder(mode) -> bool:
    """Does a hunt created in *mode* get a Drive folder (and a Solved folder in
    it) for its spreadsheets? Every mode but tabs."""
    return mode in (MODE_FILES, MODE_GROUPS)


def new_sheets_get_own_file(hunt) -> bool:
    """The mode's default: does a NEW puzzle here get a file of its own (a
    files or groups hunt), rather than a tab in the hunt's spreadsheet? In
    either mode a puzzle made in a group that HAS a file is a tab there
    instead; that is the group's to say, not the mode's."""
    return hunt is not None and mode_uses_folder(getattr(hunt, "sheet_mode", MODE_TABS))


def groups_get_files(hunt) -> bool:
    """The `groups` mode's defaults, all three of them (13 December rules 1, 3,
    8 and 9): a group gets a file when it gains its target; a puzzle's sheet
    follows its channel into its target's file, once; and goes back to a file
    of its own when its last feed tag is removed or its group is deleted. In
    the other modes none of these happens unless someone asks."""
    return hunt is not None and getattr(hunt, "sheet_mode", MODE_TABS) == MODE_GROUPS


def ungrouped_share_hunt_sheet(hunt) -> bool:
    """In a `groups` hunt, is a puzzle with no group's file to go to a TAB in
    the hunt's own (Reference) spreadsheet, beside the other ungrouped puzzles,
    rather than a file of its own? The hunt's setting (shared by default; user,
    2026-12-25), and a `groups` default only: a tabs hunt keeps every puzzle as
    a tab anyway and a files hunt gives every puzzle a file. Either way the
    sheet moves into its target's file on its first move. A new TARGET puzzle
    always gets a file of its own: that file is its group's."""
    return groups_get_files(hunt) and getattr(hunt, "shared_unassigned_sheet", True) is not False


def ungrouped_kind(hunt) -> str:
    """The kind of place (a FILE_ kind) an ungrouped puzzle's sheet lives in,
    and goes back to when it leaves a group's file: the hunt's spreadsheet, or
    a file of its own."""
    return FILE_HUNT if ungrouped_share_hunt_sheet(hunt) else FILE_OWN


def in_own_file(hunt, puzzle) -> bool:
    """Is *puzzle*'s sheet in a file that is not the hunt's spreadsheet: its
    own, its parent's (a mini), or a group's? True whenever it names one
    (google_sheet_id), in any mode. A puzzle with no sheet at all (no file id,
    no tab) is treated as what a new puzzle would be, so a failed file copy in
    a files hunt is still seen as a missing FILE."""
    if getattr(puzzle, "google_sheet_id", ""):
        return True
    if ungrouped_share_hunt_sheet(hunt) and not getattr(puzzle, "is_target", False):
        return False        # what a new ungrouped puzzle here would be: a tab
    return new_sheets_get_own_file(hunt) and not getattr(puzzle, "google_page_id", "")


def has_own_file(puzzle) -> bool:
    """Is the spreadsheet *puzzle* names ITS OWN: one it may delete, rename and
    move between the hunt's folders? It names one, it is not a subpuzzle (whose
    tab is in its parent's file) and the file is not a group's (shared_file,
    read at load). Ask this before any whole-file operation; a bare
    ``google_sheet_id`` test takes a group's file with one puzzle."""
    return (bool(getattr(puzzle, "google_sheet_id", ""))
            and not getattr(puzzle, "mini_of", None)
            and getattr(puzzle, "shared_file", False) is not True)


def group_file_title(names, kind: "str | None" = None) -> "str | None":
    """What a group's spreadsheet is called in Drive, and so in its browser tab
    (user, 2027-01-01): the name of the group whose file it is, and "Plum's Meta
    Sheet" when its target puzzle has that name too, so the file is not taken for
    the puzzle's own. *kind* (matching.MetaKind) is given only in that case. A
    file several groups share has their *names*, oldest first, worded as the
    dashboard does (groupFile.ts, narrow). None when no group names it."""
    names = list(names)
    if not names:
        return None
    if len(names) == 1:
        return f"{names[0]}'s {kind.capitalize()} Sheet" if kind else names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return f"{names[0]}, {names[1]} and {len(names) - 2} more"


def in_group_file(puzzle) -> bool:
    """Is *puzzle*'s tab in a group's file (its own tab, or its parent's block
    there)? The file then behaves as a shared one: solving moves a tab, not the
    file, and a browser tab is matched on spreadsheet and tab."""
    return (bool(getattr(puzzle, "google_sheet_id", ""))
            and getattr(puzzle, "shared_file", False) is True)


def file_kind(hunt, puzzle, recorded: "str | None" = None) -> str:
    """The kind of spreadsheet *puzzle*'s tab is in. *recorded* is the file's
    sheet_files.kind when the caller has looked it up (SheetFilesDb.kind_of);
    without it the puzzle's own shared_file flag (read at load) tells a group's
    file from a puzzle's own."""
    if getattr(puzzle, "google_sheet_id", ""):
        if recorded == FILE_GROUP or (recorded is None and in_group_file(puzzle)):
            return FILE_GROUP
        return FILE_OWN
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
