"""Pure counting rule for matching feeder answers to metas (multiple answers, stage 4).

How many feeding answers each meta still needs, and what is still unassigned.
No I/O, no store singletons: callers pass in group/puzzle objects and a
`target_of` map (group id -> target_puzzle_id, 0 when none). Mirrored in
TypeScript for the panel's instant counts; both are checked against the same
worked examples (see the stage 4 design, "The counting rule").
"""
from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

from bot.core import placements as pl
from bot.core.sheet_location import Link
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


MetaKind = Literal["meta", "metameta", "capstone", "runaround"]


def classify_meta(
    group_type: str | None, feeds_are_targets: Sequence[bool], has_informs: bool
) -> MetaKind:
    """THE rule for what kind of meta a group's target is; every Python caller
    (the board payload, the Metas table, `!feeders`, the `!feeds`
    over-fill warning, the Discord channel glyphs) goes
    through it, and frontend/src/lib/matching.ts `metaKind` mirrors it.

    *feeds_are_targets* has one entry per `feeds` member of the group OTHER than
    the group's own target (a self-feeding target is not a member here): whether
    that member is itself some group's target. *has_informs* is whether any such
    member has an `informs` edge. Precedence: Runaround by stored type; every
    `feeds` member a target -> metameta; any `feeds` member -> meta; only
    `informs` members -> capstone; no members -> the stored type (Capstone ->
    capstone, else meta)."""
    if group_type == "Runaround":
        return "runaround"
    if feeds_are_targets and all(feeds_are_targets):
        return "metameta"
    if feeds_are_targets:
        return "meta"
    if has_informs:
        return "capstone"
    return "capstone" if group_type == "Capstone" else "meta"


def group_kind(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> MetaKind:
    """`classify_meta` for *group*, read from *puzzles* (any superset of its
    members), whether or not the group's target is committed yet."""
    members = [p for p in puzzles if p.id != group.target_puzzle_id]
    feeds = [p.is_target for p in members if p.has_edge(group.id, "feeds")]
    informs = any(p.has_edge(group.id, "informs") for p in members)
    return classify_meta(group.type, feeds, informs)


def meta_kind(group: TagGroupData, puzzles: Sequence[PuzzleData]) -> MetaKind | None:
    """What the board calls this group's target (`classify_meta`), or None for
    a group with no target."""
    if (group.target_puzzle_id or 0) <= 0:
        return None
    return group_kind(group, puzzles)


def listed_metas(
    groups: Sequence[TagGroupData], puzzles: Sequence[PuzzleData]
) -> list[TagGroupData]:
    """The metas that take an expected feeding count and get matched: kind "meta"."""
    return [g for g in groups if meta_kind(g, puzzles) == "meta"]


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


def metas_rows(groups, puzzles, link_for) -> list[list]:
    """Rows for the Meta Matching tab's Metas table, one per listed meta, by group id."""
    target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
    by_id = {p.id: p for p in puzzles}
    rows = []
    for g in sorted(listed_metas(groups, puzzles), key=lambda g: g.id):
        target = by_id.get(g.target_puzzle_id or 0)
        url = link_for(target) if (link_for is not None and target is not None) else None
        answer = target.solution.upper() if target is not None and target.solved and target.solution else ""
        c = group_count(g, puzzles, target_of)
        rows.append([
            f"m:{g.id}", Link(g.name, url), answer, c.assigned, c.pending or "",
            format_expected(c.expected, c.confirmed),
            "" if c.need is None else c.need,
        ])
    return rows


def assigned_to_text(puzzle, answer, name_of: Mapping[int, str], target_of) -> str:
    """The "Assigned to" cell; blank means unassigned (see the stage 4 design)."""
    eligible = _eligible(puzzle, target_of)
    if answer is not None:
        placed = pl.effective_placements(answer, eligible)
        if placed:
            return ", ".join(name_of.get(g, "") for g in placed)
        return "Feeds nothing" if pl.answer_state(answer, eligible) == "excluded" else ""
    if puzzle.expected_answers == 0:
        return "No answer"
    if puzzle.feeds_nothing:
        return "Feeds nothing"
    return ", ".join(name_of.get(g, "") for g in eligible)


def feeders_rows(groups, puzzles, link_for) -> list[list]:
    """Rows for the Feeders table: one per answer, or a placeholder for an answerless puzzle."""
    target_of = {g.id: g.target_puzzle_id or 0 for g in groups}
    name_of = {g.id: g.name for g in groups}
    rows = []
    for p in sorted(puzzles, key=lambda p: p.id):
        if not is_feeder(p):
            continue
        link = Link(p.name, link_for(p) if link_for is not None else None)
        answers = sorted(p.answers or [], key=lambda a: a.position)
        for a in answers:
            text = a.answer.upper()
            rows.append([
                f"a:{p.id}:{a.id}", link, text, len(text.replace(" ", "")),
                assigned_to_text(p, a, name_of, target_of),
            ])
        if not answers:
            rows.append([
                f"p:{p.id}", link, "✅" if p.expected_answers == 0 else "", "",
                assigned_to_text(p, None, name_of, target_of),
            ])
    return rows


def old_tab_notes(values) -> dict[int, str]:
    """{puzzle_id: note} from the old Unassigned Feeders tab's A:E values.

    Column A is the puzzle id, E the solvers' Notes. The header row (first row),
    non-numeric ids and blank notes are skipped.
    """
    notes: dict[int, str] = {}
    for row in list(values or [])[1:]:
        if len(row) < 5 or not str(row[4]).strip():
            continue
        pid = str(row[0]).strip()
        if pid.isdigit():
            notes[int(pid)] = str(row[4])
    return notes


def first_row_by_puzzle(keys) -> dict[int, int]:
    """{puzzle_id: index of its first row} from a Feeders key column.

    Keys are `a:<pid>:<answer id>` or `p:<pid>`; anything else (the header,
    blanks) is ignored.
    """
    first: dict[int, int] = {}
    for i, key in enumerate(keys):
        parts = str(key).split(":")
        if parts[0] in ("a", "p") and len(parts) > 1 and parts[1].isdigit():
            first.setdefault(int(parts[1]), i)
    return first
