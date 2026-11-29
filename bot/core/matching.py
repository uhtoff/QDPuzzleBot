"""Pure counting rule for matching feeder answers to metas (multiple answers, stage 4).

How many feeding answers each meta still needs, and what is still unassigned.
No I/O, no store singletons: callers pass in group/puzzle objects and a
`target_of` map (group id -> target_puzzle_id, 0 when none). Mirrored in
TypeScript for the panel's instant counts; both are checked against the same
worked examples (see the stage 4 design, "The counting rule").
"""
from dataclasses import dataclass
from typing import Mapping, Sequence

from bot.core import placements as pl
from bot.store.puzzle_data import PuzzleData
from bot.store.tag_group_data import TagGroupData


@dataclass(frozen=True)
class MetaCount:
    group_id: int
    assigned: int
    pending: int
    expected: int | None
    confirmed: bool
    need: int | None  # None when expected is None; negative = over


def is_feeder(puzzle: PuzzleData) -> bool:
    return not puzzle.is_target and not puzzle.parent_puzzle_id


def is_metameta(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> bool:
    """At least one `feeds` member, and every `feeds` member is itself a target."""
    members = [p for p in puzzles if p.has_edge(group.id, "feeds")]
    return bool(members) and all(p.is_target for p in members)


def listed_metas(
    groups: Sequence[TagGroupData], puzzles: Sequence[PuzzleData]
) -> list[TagGroupData]:
    return [
        g for g in groups
        if g.type == "Metapuzzle" and (g.target_puzzle_id or 0) > 0 and not is_metameta(g, puzzles)
    ]


def _eligible(puzzle: PuzzleData, target_of: Mapping[int, int]) -> list[int]:
    return pl.eligible_targets(puzzle, lambda g: target_of.get(g, 0))


def group_count(
    group: TagGroupData, puzzles: Sequence[PuzzleData], target_of: Mapping[int, int]
) -> MetaCount:
    assigned = 0
    pending = 0
    for p in puzzles:
        if not is_feeder(p):
            continue
        eligible = _eligible(p, target_of)
        placed_here = sum(
            1 for a in p.answers or []
            if group.id in pl.effective_placements(a, eligible)
        )
        assigned += placed_here
        if p.has_edge(group.id, "feeds") and not p.solved and placed_here == 0:
            pending += 1
    expected = group.expected_feeding_answers
    need = None if expected is None else expected - assigned - pending
    return MetaCount(
        group.id, assigned, pending, expected,
        group.expected_feeding_answers_confirmed, need,
    )


def hunt_totals(
    groups: Sequence[TagGroupData], puzzles: Sequence[PuzzleData]
) -> tuple[int, int]:
    """(still_needed, unassigned)."""
    target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
    still_needed = 0
    for g in listed_metas(groups, puzzles):
        need = group_count(g, puzzles, target_of).need
        if need is not None and need > 0:
            still_needed += need
    unassigned = 0
    for p in puzzles:
        if not is_feeder(p):
            continue
        eligible = _eligible(p, target_of)
        if p.answers:
            unassigned += sum(1 for a in p.answers if pl.answer_state(a, eligible) == "unassigned")
        elif pl.is_unassigned_puzzle(p, eligible):
            unassigned += 1
    return still_needed, unassigned


def is_overfill(before: MetaCount, after: MetaCount) -> bool:
    """Confirmed count, now over, and worse than before."""
    if not after.confirmed or before.need is None or after.need is None:
        return False
    return after.need < 0 and after.need < before.need


def format_expected(count: int | None, confirmed: bool) -> str:
    if count is None:
        return ""
    return str(count) if confirmed else f"{count}?"


def format_need(need: int | None, confirmed: bool) -> str:
    if need is None:
        return ""
    text = f"{-need} over" if need < 0 else str(need)
    return text if confirmed else f"{text}?"
