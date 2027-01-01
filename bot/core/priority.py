"""What priority each puzzle and group shows: how much its answer is needed.

Only what a person chose is stored. What is shown is worked out here, by one pure
function, for the board and for Discord alike; nothing else decides a priority. The
rules (user, 2026-12-31 and 2027-01-01), with examples, are in
docs/superpowers/specs/2027-01-01-priority-follows-design.md.
"""
from dataclasses import dataclass
from typing import Collection, Iterable, Optional

from bot.core.constants import PRIORITIES, PRIORITY_SOLVED

UNSET = "medium"          # shown when nobody has set it and it follows nothing
UNNEEDED = "low"          # shown when all it feeds is solved
_RANK = {p: i for i, p in enumerate(PRIORITIES)}


@dataclass(frozen=True)
class PuzzleFacts:
    """One puzzle, as the rules need it."""
    id: int
    name: str
    solved: bool
    own: Optional[str]              # what a person set; None (or a stray value): nobody has
    kept: bool                      # set while all it feeds was solved
    feeds: Collection[int]          # the groups it has a feeds tag to
    informs: Collection[int]
    groups: Collection[int]         # every group it is tagged to, whatever the tag
    parent: Optional[int]           # a child's parent puzzle
    all_placed: bool                # every answer it is expected to give has a meta


@dataclass(frozen=True)
class GroupFacts:
    id: int
    name: str
    target: int                     # the target puzzle's id; 0 for a plain group
    own: Optional[str]


@dataclass(frozen=True)
class Shown:
    priority: str                   # one of PRIORITIES, or "solved"
    own: Optional[str]
    unset: str                      # what it would show if nobody had set it
    floor: Optional[str] = None     # the lowest a person may set; None: no limit
    floor_from: tuple[str, ...] = ()    # what holds it there, by name
    unneeded: bool = False          # all it feeds is solved


@dataclass(frozen=True)
class Priorities:
    puzzles: dict[int, Shown]
    groups: dict[int, Shown]


def rank(priority: str) -> int:
    return _RANK[priority]


def _stored(value: Optional[str]) -> Optional[str]:
    return value if value in _RANK else None


def _without_loops(follows: dict[int, set[int]]) -> dict[int, set[int]]:
    """*follows* without the links that lead back to where they start: two metas
    feeding each other would otherwise hold each other up for good."""
    left = {pid: set(up) for pid, up in follows.items() if up}
    while True:             # only puzzles in a loop, or between two, survive this
        held = {t for up in left.values() for t in up}
        trimmed = {pid: kept for pid, up in left.items()
                   if pid in held and (kept := up & left.keys())}
        if trimmed == left:
            break
        left = trimmed

    def leads_back(pid: int, via: int) -> bool:
        seen, todo = {via}, [via]
        while todo:
            at = todo.pop()
            if at == pid:
                return True
            new = left.get(at, set()) - seen
            seen |= new
            todo.extend(new)
        return False

    return {pid: {t for t in up if not (pid in left and t in left and leads_back(pid, t))}
            for pid, up in follows.items()}


def _followed_first(follows: dict[int, set[int]]) -> Iterable[int]:
    """Every puzzle, each after all it follows. *follows* has no loops."""
    waiting = {pid: len(up) for pid, up in follows.items()}
    followers: dict[int, list[int]] = {}
    for pid, up in follows.items():
        for t in up:
            followers.setdefault(t, []).append(pid)
    ready = [pid for pid, n in waiting.items() if not n]
    while ready:
        pid = ready.pop()
        yield pid
        for f in followers.get(pid, ()):
            waiting[f] -= 1
            if not waiting[f]:
                ready.append(f)


def work_out(puzzles: Iterable[PuzzleFacts], groups: Iterable[GroupFacts]) -> Priorities:
    """Every puzzle's and group's shown priority. *puzzles* must be the whole hunt's,
    children included."""
    by_id = {p.id: p for p in puzzles}
    group = {g.id: g for g in groups}
    own = {pid: _stored(p.own) for pid, p in by_id.items()}
    for g in group.values():
        # A plain group that was given a target: what it had is the target's, until
        # somebody sets the target.
        if g.target in own and own[g.target] is None:
            own[g.target] = _stored(g.own)
    group_shows = {g.id: _stored(g.own) or UNSET for g in group.values()}

    def target_of(gid: int) -> Optional[PuzzleFacts]:
        return by_id.get(group[gid].target) if gid in group else None

    follows: dict[int, set[int]] = {}       # the open puzzles it is needed for
    plain: dict[int, list[int]] = {}        # the plain groups it is in
    unneeded: set[int] = set()              # all it feeds is solved
    for pid, p in by_id.items():
        fed = {t.id: t for t in map(target_of, p.feeds) if t is not None and t.id != pid}
        if p.parent in by_id:
            fed[p.parent] = by_id[p.parent]
        follows[pid] = {t.id for t in fed.values() if not t.solved}
        if fed and not follows[pid] and p.all_placed:
            unneeded.add(pid)
        # A group it is the target of is not another tag.
        tagged = [gid for gid in p.groups if gid in group and group[gid].target != pid]
        plain[pid] = [gid for gid in tagged if not group[gid].target]
        if len(tagged) == 1 and tagged[0] in p.informs:
            informed = target_of(tagged[0])
            if informed is not None and not informed.solved:
                follows[pid].add(informed.id)
    follows = _without_loops(follows)

    # What each puzzle would show unsolved; Shown replaces it with "solved" at the end.
    shows: dict[int, str] = {}
    result: dict[int, Shown] = {}
    for pid in _followed_first(follows):
        p, mine = by_id[pid], own[pid]
        held = [(shows[t], by_id[t].name) for t in follows[pid]]
        held += [(group_shows[gid], group[gid].name) for gid in plain[pid]
                 if rank(group_shows[gid]) > rank(UNSET)]
        floor, names = None, ()
        if held:
            floor = max((priority for priority, _ in held), key=rank)
            names = tuple(sorted({n for priority, n in held if priority == floor}, key=str.casefold))
            unset = floor
            shows[pid] = max(floor, mine or floor, key=rank)
        elif pid in unneeded:
            unset = UNNEEDED
            shows[pid] = mine if mine and p.kept else UNNEEDED
        else:
            unset = max((group_shows[gid] for gid in plain[pid]), key=rank, default=UNSET)
            shows[pid] = mine or unset
        if p.solved:
            result[pid] = Shown(PRIORITY_SOLVED, mine, unset)
        else:
            result[pid] = Shown(shows[pid], mine, unset, floor, names,
                                unneeded=not held and pid in unneeded)

    return Priorities(result, {
        g.id: result[g.target] if g.target in result
        else Shown(group_shows[g.id], _stored(g.own), UNSET)
        for g in group.values()})
