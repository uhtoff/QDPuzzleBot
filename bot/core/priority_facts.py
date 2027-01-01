"""A hunt's puzzles and groups as bot/core/priority.py needs them.

Two readers use the rule: the board, from the payload it has already built
(bot/web/data.py), and everything else, from one light read of the database here.
Both make a puzzle's facts with `puzzle_facts`.
"""
import logging
from typing import Collection, Iterable, Optional

from bot.core.constants import PRIORITY_SOLVED
from bot.core.placements import eligible_group_ids, every_answer_has_a_meta
from bot.core.priority import UNSET, GroupFacts, Priorities, PuzzleFacts, work_out
from bot.store import PuzzleJsonDb
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData

logger = logging.getLogger(__name__)


def puzzle_facts(
    *, id: int, name: str, solved: bool, own: Optional[str], kept: bool,
    memberships: Iterable[tuple[int, Collection[str], int]], parent: Optional[int],
    answers: Iterable[tuple[Collection[int], bool]], expected_answers: Optional[int],
) -> PuzzleFacts:
    """*memberships*: (group id, edges, the group's target id or 0) per group it is
    tagged to. *answers*: (groups it is placed on, feeds nothing) per answer of its own."""
    memberships = list(memberships)
    light = PuzzleData(
        mini_of=parent, expected_answers=expected_answers or 1,
        answers=[AnswerData(placements=list(placed), feeds_nothing=nothing)
                 for placed, nothing in answers])
    return PuzzleFacts(
        id=id, name=name, solved=solved, own=own or None, kept=kept,
        feeds={gid for gid, edges, _ in memberships if "feeds" in edges},
        informs={gid for gid, edges, _ in memberships if "informs" in edges},
        groups={gid for gid, _, _ in memberships},
        parent=parent,
        all_placed=every_answer_has_a_meta(light, eligible_group_ids(memberships)))


def hunt_facts(hunt_id: int) -> tuple[list[PuzzleFacts], list[GroupFacts]]:
    """Every puzzle (children included) and group of the hunt, from the database."""
    rows = PuzzleJsonDb.priority_rows(hunt_id)
    groups = [GroupFacts(g["id"], g["name"] or "", g["target_puzzle_id"] or 0, g["priority"] or None)
              for g in rows.groups]
    target = {g.id: g.target for g in groups}
    edges: dict[int, dict[int, set[str]]] = {}
    for tag in rows.tags:
        edges.setdefault(tag["puzzle_id"], {}).setdefault(tag["tag_group_id"], set()).add(tag["edge_type"])
    placed: dict[int, list[int]] = {}
    for placement in rows.placements:
        placed.setdefault(placement["answer_id"], []).append(placement["tag_group_id"])
    answers: dict[int, list[tuple[list[int], bool]]] = {}
    for answer in rows.answers:
        answers.setdefault(answer["puzzle_id"], []).append(
            (placed.get(answer["id"], []), bool(answer["feeds_nothing"])))
    return [puzzle_facts(
        id=p["id"], name=p["name"] or "", solved=bool(p["solved"]), own=p["priority"],
        kept=bool(p["priority_kept"]), parent=p["parent"],
        memberships=[(gid, kinds, target.get(gid, 0)) for gid, kinds in edges.get(p["id"], {}).items()],
        answers=answers.get(p["id"], []), expected_answers=p["expected_answers"],
    ) for p in rows.puzzles], groups


def hunt_priorities(hunt_id: int) -> Priorities:
    """What every puzzle and group of the hunt shows, from the database."""
    return work_out(*hunt_facts(hunt_id))


def shown_priority(puzzle: PuzzleData) -> str:
    """What *puzzle* shows, for a message about it. If that cannot be worked out,
    what is stored: a priority must never cost a puzzle its message."""
    try:
        shown = hunt_priorities(puzzle.hunt_id).puzzles.get(puzzle.id)
        if shown is not None:
            return shown.priority
    except Exception:
        logger.exception("could not work out the priority of puzzle %s", puzzle.id)
    return PRIORITY_SOLVED if puzzle.solved else puzzle.priority or UNSET
