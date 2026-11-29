"""Pure rules for per-answer placement (multiple answers, stage 3).

An answer is *placed* on the tag groups (metas) it feeds. No I/O, no store
singletons: callers pass in the puzzle/answer objects and an `eligible` set of
group ids (the puzzle's feeds-edge groups that still have a target).
"""
from typing import Callable, Collection, Literal, Sequence

from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData

AnswerState = Literal["assigned", "excluded", "unassigned"]


def eligible_targets(puzzle: PuzzleData, target_of: Callable[[int], int]) -> list[int]:
    """Feeds-edge group ids with a target puzzle, in puzzle.tags order."""
    return [
        gid for gid in puzzle.tags
        if puzzle.has_edge(gid, "feeds") and target_of(gid) > 0
    ]


def effective_placements(answer: AnswerData, eligible: Collection[int]) -> list[int]:
    """Stored placements that are still eligible (lost feeds edges drop out)."""
    return [gid for gid in answer.placements if gid in eligible]


def answer_state(answer: AnswerData, eligible: Collection[int]) -> AnswerState:
    if effective_placements(answer, eligible):
        return "assigned"
    if answer.no_meta:
        return "excluded"
    return "unassigned"


def is_unassigned_puzzle(puzzle: PuzzleData, eligible: Collection[int]) -> bool:
    if puzzle.is_target or puzzle.parent_puzzle_id:
        return False
    answers = puzzle.answers or []
    if not answers:
        if puzzle.expected_answers == 0:
            return False
        return not eligible and not puzzle.no_meta
    return any(answer_state(a, eligible) == "unassigned" for a in answers)


def auto_place(puzzle: PuzzleData, answer: AnswerData, eligible: Sequence[int]) -> bool:
    if puzzle.no_meta:
        if answer.no_meta:
            return False
        answer.no_meta = True
        puzzle.answers_dirty = True
        return True
    if len(eligible) == 1 and answer.placements != [eligible[0]]:
        answer.placements = [eligible[0]]
        puzzle.answers_dirty = True
        return True
    return False


def place(puzzle: PuzzleData, answer: AnswerData, gid: int, *, only: bool) -> bool:
    changed = False
    if only:
        if answer.placements != [gid]:
            answer.placements = [gid]
            changed = True
    elif gid not in answer.placements:
        answer.placements = [*answer.placements, gid]
        changed = True
    if answer.no_meta:
        answer.no_meta = False
        changed = True
    if puzzle.no_meta:
        puzzle.no_meta = False
        changed = True
    if changed:
        puzzle.answers_dirty = True
    return changed


def place_all(puzzle: PuzzleData, gid: int, *, only: bool) -> bool:
    changed = False
    for a in puzzle.answers or []:
        changed = place(puzzle, a, gid, only=only) or changed
    return changed


def unplace(puzzle: PuzzleData, answer: AnswerData, gid: int) -> bool:
    if gid not in answer.placements:
        return False
    answer.placements = [g for g in answer.placements if g != gid]
    puzzle.answers_dirty = True
    return True


def unplace_all(puzzle: PuzzleData, gid: int) -> bool:
    changed = False
    for a in puzzle.answers or []:
        changed = unplace(puzzle, a, gid) or changed
    return changed


def set_answer_no_meta(puzzle: PuzzleData, answer: AnswerData, on: bool) -> bool:
    changed = False
    if answer.no_meta != on:
        answer.no_meta = on
        changed = True
    if on and answer.placements:
        answer.placements = []
        changed = True
    if changed:
        puzzle.answers_dirty = True
    return changed


def set_puzzle_no_meta(puzzle: PuzzleData, on: bool) -> bool:
    changed = False
    if puzzle.no_meta != on:
        puzzle.no_meta = on
        changed = True
    for a in puzzle.answers or []:
        if a.no_meta != on:
            a.no_meta = on
            changed = True
        if on and a.placements:
            a.placements = []
            changed = True
    if changed:
        puzzle.answers_dirty = True
    return changed
