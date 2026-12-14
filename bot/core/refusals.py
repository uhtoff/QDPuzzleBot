"""Service refusal codes (RuntimeError text) as the one sentence the user sees,
shared by the Discord cog and the web routes."""
from __future__ import annotations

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
