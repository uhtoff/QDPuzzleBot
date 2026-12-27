"""Pure rules for per-answer placement (multiple answers, stage 3).

An answer is *placed* on the tag groups (metas) it feeds. No I/O, no store
singletons: callers pass in the puzzle/answer objects and an `eligible` set of
group ids (the puzzle's feeds-edge groups that still have a target).
"""
from typing import Callable, Collection, Iterable, Literal, Sequence

from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData

AnswerState = Literal["assigned", "excluded", "unassigned"]


def eligible_group_ids(memberships: Iterable[tuple[int, Collection[str], int]]) -> list[int]:
    """THE eligibility rule, on (group id, edges, group's target id) memberships:
    the groups an answer can be placed on are the feeds-edge ones with a target.
    In input order. bot/web/data.py applies it to the board payload."""
    return [gid for gid, edges, target in memberships if "feeds" in edges and target > 0]


def plain_group_ids(memberships: Iterable[tuple[int, Collection[str], int]]) -> list[int]:
    """The plain groups (no target puzzle) among the same memberships. Being in one
    is enough not to be unassigned (user, 2026-12-27), whatever the edge."""
    return [gid for gid, _edges, target in memberships if target <= 0]


def eligible_targets(puzzle: PuzzleData, target_of: Callable[[int], int]) -> list[int]:
    """Feeds-edge group ids with a target puzzle, in puzzle.tags order."""
    return eligible_group_ids(
        (gid, puzzle.tag_edges.get(gid, set()), target_of(gid))
        for gid in puzzle.tags if puzzle.has_edge(gid, "feeds")
    )


def effective_placements(answer: AnswerData, eligible: Collection[int]) -> list[int]:
    """Stored placements that are still eligible (lost feeds edges drop out)."""
    return [gid for gid in answer.placements if gid in eligible]


def answer_state(answer: AnswerData, eligible: Collection[int]) -> AnswerState:
    if effective_placements(answer, eligible):
        return "assigned"
    if answer.feeds_nothing:
        return "excluded"
    return "unassigned"


def is_unassigned(
    *, excluded: bool, answers: Sequence[tuple[Collection[int], bool]],
    expected_answers: int, feeds_nothing: bool, eligible: Collection[int],
    in_plain_group: bool = False,
) -> bool:
    """THE "unassigned" rule (the Unassigned Feeders bucket and count), on plain
    values. *excluded*: never unassigned -- a child puzzle (its answers belong to
    its parent); the board's card groups also pass a target puzzle, which keeps
    the one card under its own group (user, 2026-12-11). *answers*: one
    (stored placements, feeds_nothing) per answer. No answers yet: unassigned unless
    it expects none, is flagged feeds-nothing, or has an eligible group to feed.
    Otherwise: any answer neither placed on an eligible group nor excluded.
    *in_plain_group*: a puzzle in a group with no target (`plain_group_ids`) is
    never unassigned (user, 2026-12-27).
    bot/web/data.py applies it to the board payload."""
    if excluded or in_plain_group:
        return False
    if not answers:
        if expected_answers == 0:
            return False
        return not eligible and not feeds_nothing
    return any(
        not a_feeds_nothing and not any(g in eligible for g in placements)
        for placements, a_feeds_nothing in answers
    )


def is_unassigned_puzzle(puzzle: PuzzleData, eligible: Collection[int],
                         in_plain_group: bool = False) -> bool:
    return is_unassigned(
        excluded=bool(puzzle.mini_of),
        answers=[(a.placements, a.feeds_nothing) for a in puzzle.answers or []],
        expected_answers=puzzle.expected_answers,
        feeds_nothing=puzzle.feeds_nothing,
        eligible=eligible,
        in_plain_group=in_plain_group,
    )


def auto_place(puzzle: PuzzleData, answer: AnswerData, eligible: Sequence[int]) -> bool:
    if puzzle.feeds_nothing:
        if answer.feeds_nothing:
            return False
        answer.feeds_nothing = True
        puzzle.answers_dirty = True
        return True
    # One eligible group: the answer goes there. Several: a single-answer puzzle's
    # answer goes to all of them, as place_on_join does when a solved puzzle is
    # tagged into a second group (user, 2026-12-12); a multi-answer puzzle's
    # answers wait for someone to choose.
    if not eligible or (len(eligible) > 1 and is_multi_answer(puzzle)):
        return False
    wanted = list(eligible)
    if answer.placements == wanted:
        return False
    answer.placements = wanted
    puzzle.answers_dirty = True
    return True


def is_multi_answer(puzzle: PuzzleData) -> bool:
    """Two or more answers, given or expected (the roll-up's "k of n" total)."""
    return max(len(puzzle.answers or []), puzzle.expected_answers or 0) >= 2


def every_answer_has_a_meta(puzzle: PuzzleData, eligible: Collection[int]) -> bool:
    """Whether every answer *puzzle* is expected to give has a meta to go to
    (user, 2026-12-27). An answer already in must be placed on one, or be marked
    "feeds nothing". An answer still to come has no placement to read, so it
    needs a meta of its own: one the puzzle feeds that holds none of its answers.
    Three answers expected and one meta fed: False, the others could go anywhere.
    A child puzzle's answers all go to its parent: always True.
    *eligible*: the puzzle's eligible groups (see effective_placements)."""
    if puzzle.mini_of:
        return True
    answers = puzzle.answers or []
    if any(answer_state(a, eligible) == "unassigned" for a in answers):
        return False
    used = {gid for a in answers for gid in effective_placements(a, eligible)}
    to_come = max((puzzle.expected_answers or 1) - len(answers), 0)
    return to_come <= len(set(eligible) - used)


def place_on_join(puzzle: PuzzleData, gid: int, eligible: Collection[int]) -> bool:
    """A feeds tag to a group with a target: which answers join it.

    A single-answer puzzle's answer joins it as well as wherever it already is,
    and every "feeds nothing" flag is cleared. A multi-answer puzzle keeps the
    answers already on another meta where they are, and an answer flagged
    "feeds nothing" stays out (user, 2026-12-06): only its unplaced answers join.
    A puzzle-level "feeds nothing" is still cleared, as tagging it is a choice.
    *eligible*: the puzzle's eligible groups (see effective_placements)."""
    if not is_multi_answer(puzzle):
        changed = place_all(puzzle, gid, only=False)
        return set_puzzle_feeds_nothing(puzzle, False) or changed
    changed = puzzle.feeds_nothing and set_puzzle_feeds_nothing(puzzle, False)
    for a in puzzle.answers or []:
        if a.feeds_nothing or any(g != gid for g in effective_placements(a, eligible)):
            continue
        changed = place(puzzle, a, gid, only=False) or changed
    return bool(changed)


def place(puzzle: PuzzleData, answer: AnswerData, gid: int, *, only: bool) -> bool:
    changed = False
    if only:
        if answer.placements != [gid]:
            answer.placements = [gid]
            changed = True
    elif gid not in answer.placements:
        answer.placements = [*answer.placements, gid]
        changed = True
    if answer.feeds_nothing:
        answer.feeds_nothing = False
        changed = True
    if puzzle.feeds_nothing:
        puzzle.feeds_nothing = False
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


def set_answer_feeds_nothing(puzzle: PuzzleData, answer: AnswerData, on: bool) -> bool:
    changed = False
    if answer.feeds_nothing != on:
        answer.feeds_nothing = on
        changed = True
    if on and answer.placements:
        answer.placements = []
        changed = True
    if changed:
        puzzle.answers_dirty = True
    return changed


def set_puzzle_feeds_nothing(puzzle: PuzzleData, on: bool) -> bool:
    changed = False
    if puzzle.feeds_nothing != on:
        puzzle.feeds_nothing = on
        changed = True
    for a in puzzle.answers or []:
        if a.feeds_nothing != on:
            a.feeds_nothing = on
            changed = True
        if on and a.placements:
            a.placements = []
            changed = True
    if changed:
        puzzle.answers_dirty = True
    return changed
