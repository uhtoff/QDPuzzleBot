"""Service refusal codes (RuntimeError text) as the one sentence the user sees,
shared by the Discord cog and the web routes."""
from __future__ import annotations

from bot.core.constants import PRIORITIES, format_priority
from bot.core.errors import PriorityRefused
from bot.store.puzzle_data import PuzzleData

# `!solve` / `!solve_mini` on a puzzle whose answers are all in.
ALREADY_SOLVED = "This puzzle appears to already be solved"

MINI_REFUSALS = {
    "no_minis": "This puzzle has no minis.",
    "mini_no_tags": "A mini can't be tagged into a group.",
    "mini_of_a_mini": "A mini can't have minis of its own.",
    "mini_exists": "This puzzle already has a mini with that name.",
    "is_mini": "This puzzle is a mini, so it can't be a group's target.",
    "mini_as_target": "A mini can't be a clue's target. Use the puzzle it belongs to.",
    "mini_clue_on_parent": (
        "A mini's clue already counts as its puzzle's own, "
        "so it can't be assigned to that puzzle."),
}


def below_minis_message(n: int) -> str:
    """The sentence for ValueError("below_minis"): a hand-set Expect under the
    *n* answers the group's minis give."""
    return f"It can't be set below the {n} answers its minis give."


def priority_refusal(exc: PriorityRefused) -> str:
    """Why a priority was not set."""
    if exc.code == "puzzle_solved":
        return "A solved puzzle's priority is always Solved."
    if exc.code == "priority_too_low":
        return (f"It can't be lower than {format_priority(exc.floor)}: "
                f"{', '.join(exc.floor_from)} {'is' if len(exc.floor_from) == 1 else 'are'} "
                f"{format_priority(exc.floor)}.")
    return f"Priority should be one of {', '.join(PRIORITIES)}, or follow."


def evidence_target_refusal(source: PuzzleData | None,
                            target: PuzzleData | None) -> str | None:
    """The refusal code for a NEW clue target, or None when it is allowed."""
    if target is None:
        return None
    # A mini is refused as a target whatever the source: a sourceless clue and a
    # canvas region (no source puzzle) are refused too.
    if target.mini_of:
        return "mini_as_target"
    if source is not None and source.mini_of == target.id:
        return "mini_clue_on_parent"
    return None


# Why a sheet was not moved (PuzzleService.move_block, ensure_group_file and the
# moves built on them: bot/core/sheet_ops.py).
SHEET_MOVE_REFUSALS = {
    "mini": "A subpuzzle's sheet moves with its parent's. Use the parent puzzle.",
    "solved": "A solved puzzle's sheet stays where it is. (Collecting a group takes "
              "its solved puzzles too.)",
    "on_solved_sheet": "Its tab is on the solved spreadsheet, so it can't be moved.",
    "no_sheet": "This puzzle has no sheet to move.",
    "no_folder": "This hunt has no Drive folder, so a puzzle can't have a file of its own.",
    "already_there": "Its sheet is already there.",
    "sheets_error": "Google Sheets failed part-way. Nothing has changed; try again.",
    "not_saved": "The move could not be saved. Nothing has changed; try again.",
    "no_group": "That group has gone.",
    "no_puzzle": "That puzzle has gone.",
    "group_no_target": "That group has no target puzzle, so it can't have a file.",
    "target_not_in_a_file": (
        "That group's target puzzle is a tab in the hunt's spreadsheet, not a file, "
        "so the group can't have a file."),
    "no_group_file": "That group has no file.",
    "bad_sheet_group": "That group isn't in this hunt.",
    "group_target": (
        "This puzzle is its group's target: the group's file is the one it is in, "
        "so it stays there."),
    "already_own": "That group's file is already its own.",
    "not_needed": "Nothing needed moving.",
    "error": "Something went wrong. Nothing has changed for it; try again.",
}


def sheet_move_refusal(reason: str) -> str:
    """The sentence for a sheet-move refusal code."""
    return SHEET_MOVE_REFUSALS.get(reason, f"Not moved ({reason}).")


def fold_sheets_summary(result: dict) -> str:
    """What is said once a fold has carried sheets into the destination
    group's file (bot/core/sheet_ops.fold_sheets)."""
    if not result.get("ok"):
        return f":x: The sheets were not moved. {sheet_move_refusal(result['reason'])}"
    n = len(result["moved"])
    lines = []
    if n:
        lines.append(f":card_index_dividers: Moved {n} sheet{'s' if n != 1 else ''} into "
                     f"**{result['group']}**'s file ({'their links have' if n != 1 else 'its link has'} "
                     f"changed): {result['file_url']}")
    lines.extend(f":warning: **{f['name']}**'s sheet was not moved. "
                 f"{sheet_move_refusal(f['reason'])}" for f in result["failed"])
    return "\n".join(lines)


# Why a hand-added tab was not registered (sheet_ops.register_tab).
REGISTER_REFUSALS = {
    "tab_not_found": "That tab isn't there any more, or it already belongs to a puzzle.",
    "tab_being_edited": "Someone is typing in that tab, so it was left where it is. "
                        "Try again in a moment.",
    "puzzle_not_found": "That puzzle no longer exists.",
    "puzzle_has_no_sheet": "This puzzle has no sheet of its own yet, so a tab can't be put with it.",
    "register_failed": "Google Sheets refused the change, so the tab was left as it was. "
                       "Try again shortly.",
    "gsheet_unavailable": "Google Sheets isn't available right now.",
}

# Why a puzzle template was not added (sheet_ops.add_template).
TEMPLATE_REFUSALS = {
    "solved_no_sheets": "You can't add sheets to a solved puzzle.",
    "no_templates": "There are no templates set up on this site.",
    "template_not_found": "That template isn't there any more. Try again and pick from the list.",
    "puzzle_not_found": "That puzzle no longer exists.",
    "puzzle_has_no_sheet": "This puzzle has no sheet of its own yet, so a template can't be put with it.",
    "template_failed": "Google Sheets refused the copy, so nothing was added. Try again shortly.",
    "gsheet_unavailable": "Google Sheets isn't available right now.",
}
