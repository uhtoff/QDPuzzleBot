"""The pure answer seam: every answer write goes through here.

Keeps ``puzzle.solution`` (the derived display string), ``solved`` and the
expected-answer count consistent with each other. Pure: no DB, Discord or sheets
calls, and it never commits. Callers persist ``puzzle.answers`` when
``puzzle.answers_dirty`` is set.
"""
import datetime
import logging
from typing import List, Optional

from bot.core.constants import COMPLETE_MARK, PARTIAL_STATUS, UNSOLVED_STATUS
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData

logger = logging.getLogger(__name__)


class AnswerCountShort(Exception):
    """A solve would leave fewer answers than the declared count."""

    def __init__(self, have: int, expected: int) -> None:
        super().__init__(f"{have} of {expected} answers")
        self.have = have
        self.expected = expected


def is_declared(puzzle: PuzzleData) -> bool:
    """A count someone stated, not the default 1 and not a guess."""
    return bool(puzzle.expected_answers_confirmed and puzzle.expected_answers > 1)


def parse_expected(text: str) -> tuple[int, bool]:
    """Parse '3' -> (3, True) or '3?' -> (3, False); ValueError outside 1-50."""
    raw = text.strip()
    confirmed = True
    if raw.endswith("?"):
        confirmed = False
        raw = raw[:-1].strip()
    if not raw.isdigit():
        raise ValueError(f"not a number: {text!r}")
    count = int(raw)
    if not 1 <= count <= 50:
        raise ValueError("the count must be between 1 and 50")
    return count, confirmed


def split_answers(text: Optional[str]) -> List[str]:
    """Split on '/', strip, upper-case; drop empty fragments and the completion mark."""
    if not text:
        return []
    out = []
    for frag in text.split("/"):
        frag = frag.strip().upper()
        if frag and frag != COMPLETE_MARK:
            out.append(frag)
    return out


def _new_row(text: str, position: int, by: Optional[str]) -> AnswerData:
    return AnswerData(
        id=0,
        answer=text,
        position=position,
        created_by=by,
        created_at=datetime.datetime.now(datetime.timezone.utc),
    )


def _replace_by_position(puzzle: PuzzleData, rows: List[AnswerData], texts: List[str],
                         by: Optional[str]) -> None:
    """Set texts on existing rows by position (keeping ids), drop surplus, append extras."""
    rows.sort(key=lambda r: r.position)
    keep = rows[:len(texts)]
    for row, text in zip(keep, texts):
        row.answer = text
    next_pos = max((r.position for r in keep), default=0) + 1
    for text in texts[len(keep):]:
        keep.append(_new_row(text, next_pos, by))
        next_pos += 1
    rows[:] = keep
    puzzle.answers = rows
    puzzle.answers_dirty = True


def ensure_loaded(puzzle: PuzzleData) -> List[AnswerData]:
    """Return puzzle.answers, never None. The solution string wins on drift."""
    from_string = split_answers(puzzle.solution)
    if puzzle.answers is None:
        fresh: List[AnswerData] = []
        _replace_by_position(puzzle, fresh, from_string, None)
        _heal_count(puzzle, fresh)
        return fresh
    rows = puzzle.answers
    current = [a.answer.strip().upper() for a in sorted(rows, key=lambda r: r.position)]
    if current != from_string:
        logger.warning(
            "puzzle %s: answers rows %r drifted from solution %r; the string wins",
            puzzle.id, current, puzzle.solution,
        )
        _replace_by_position(puzzle, rows, from_string, None)
    _heal_count(puzzle, rows)
    return rows


def _heal_count(puzzle: PuzzleData, rows: List[AnswerData]) -> None:
    """Make the count agree with the stored solved flag, which wins."""
    have = len(rows)
    if puzzle.solved and have < puzzle.expected_answers:
        logger.warning("puzzle %s: solved with %d of %d answers; count lowered",
                       puzzle.id, have, puzzle.expected_answers)
        puzzle.expected_answers = have
        puzzle.answers_dirty = True
    elif not puzzle.solved and have > 0 and have >= puzzle.expected_answers:
        logger.warning("puzzle %s: unsolved with %d of %d answers; count raised",
                       puzzle.id, have, puzzle.expected_answers)
        puzzle.expected_answers = have + 1
        puzzle.expected_answers_confirmed = False
        puzzle.answers_dirty = True


def derive_solution(puzzle: PuzzleData) -> str:
    rows = sorted(puzzle.answers or [], key=lambda r: r.position)
    if rows:
        return "/".join(r.answer for r in rows)
    if puzzle.expected_answers == 0 and puzzle.solved:
        return COMPLETE_MARK
    return ""


def _append(rows: List[AnswerData], texts: List[str], by: Optional[str]) -> None:
    next_pos = max((r.position for r in rows), default=0) + 1
    for text in texts:
        rows.append(_new_row(text, next_pos, by))
        next_pos += 1


def sync_status(puzzle: PuzzleData, *, was_solved: bool) -> None:
    has_answers = bool(puzzle.answers)
    if puzzle.solved:
        if not was_solved:
            puzzle.status = "solved"
    elif was_solved or has_answers:
        puzzle.status = PARTIAL_STATUS if has_answers else UNSOLVED_STATUS
    elif puzzle.status == PARTIAL_STATUS:
        puzzle.status = UNSOLVED_STATUS


def answer_progress(puzzle: PuzzleData) -> Optional[str]:
    have = len(puzzle.answers or [])
    if puzzle.expected_answers <= 1 and have <= 1:
        return None
    mark = "" if puzzle.expected_answers_confirmed else "?"
    return f"{have} of {puzzle.expected_answers}{mark}"


def solve_shortfall(puzzle: PuzzleData, text: str) -> Optional[tuple[int, int]]:
    """(have_after, expected) when solving with text would fall short of a declared count."""
    if not is_declared(puzzle) or text.strip() == COMPLETE_MARK:
        return None
    have = len(split_answers(puzzle.solution)) + len(split_answers(text))
    if have < puzzle.expected_answers:
        return have, puzzle.expected_answers
    return None


def _finish(puzzle: PuzzleData, was_solved: bool) -> None:
    puzzle.solution = derive_solution(puzzle)
    puzzle.answers_dirty = True
    sync_status(puzzle, was_solved=was_solved)


def record_solve(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> None:
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    if text.strip() == COMPLETE_MARK and not rows:
        puzzle.expected_answers = 0
    else:
        _append(rows, split_answers(text), by)
        puzzle.expected_answers = len(rows)
    puzzle.expected_answers_confirmed = True
    puzzle.solved = True
    _finish(puzzle, was_solved)


def record_partial(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> None:
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    _append(rows, split_answers(text), by)
    if len(rows) >= puzzle.expected_answers:
        if is_declared(puzzle):
            puzzle.solved = True
        else:
            puzzle.expected_answers = len(rows) + 1
            puzzle.expected_answers_confirmed = False
            puzzle.solved = False
    else:
        puzzle.solved = False
    _finish(puzzle, was_solved)


def record_add(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> None:
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    _append(rows, split_answers(text), by)
    if was_solved:
        puzzle.expected_answers = len(rows)
    else:
        puzzle.solved = len(rows) >= puzzle.expected_answers
    _finish(puzzle, was_solved)


def record_change(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> None:
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    _replace_by_position(puzzle, rows, split_answers(text), by)
    if was_solved:
        puzzle.expected_answers = len(puzzle.answers or [])
    else:
        puzzle.solved = len(puzzle.answers or []) >= puzzle.expected_answers
    _finish(puzzle, was_solved)


def record_unsolve(puzzle: PuzzleData) -> None:
    was_solved = puzzle.solved
    puzzle.answers = []
    puzzle.expected_answers = 1
    puzzle.expected_answers_confirmed = True
    puzzle.solved = False
    _finish(puzzle, was_solved)


def record_set_expected(puzzle: PuzzleData, count: int, *, confirmed: bool) -> None:
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    puzzle.expected_answers = count
    puzzle.expected_answers_confirmed = confirmed
    puzzle.solved = len(rows) >= count
    _finish(puzzle, was_solved)


def record_remove(puzzle: PuzzleData, answer_id: int) -> None:
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    target = next((r for r in rows if r.id == answer_id), None)
    if target is None:
        raise LookupError(f"no answer with id {answer_id}")
    rows.remove(target)
    puzzle.solved = len(rows) >= puzzle.expected_answers
    _finish(puzzle, was_solved)


def record_edit(puzzle: PuzzleData, answer_id: int, text: str) -> None:
    texts = split_answers(text)
    if len(texts) != 1:
        raise ValueError("an edit must give exactly one answer")
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    target = next((r for r in rows if r.id == answer_id), None)
    if target is None:
        raise LookupError(f"no answer with id {answer_id}")
    target.answer = texts[0]
    _finish(puzzle, was_solved)


def would_reopen_on_remove(puzzle: PuzzleData) -> bool:
    """Whether taking back one answer would drop a solved puzzle below its count
    (the count never changes on a remove). Pure: counts the loaded rows, else the
    solution string, and mutates nothing. A solved puzzle with no answers (the
    completion mark) has nothing to take back, so False."""
    have = len(puzzle.answers or split_answers(puzzle.solution))
    return bool(puzzle.solved and have > 0 and have - 1 < puzzle.expected_answers)


def find_answer(puzzle: PuzzleData, ref: str) -> AnswerData:
    rows = sorted(ensure_loaded(puzzle), key=lambda r: r.position)
    needle = ref.strip().upper()
    hits = [r for r in rows if r.answer.strip().upper() == needle]
    if len(hits) > 1:
        raise ValueError(f"{ref!r} matches more than one answer")
    if hits:
        return hits[0]
    if needle.isdigit() and 1 <= int(needle) <= len(rows):
        return rows[int(needle) - 1]
    raise LookupError(f"no answer matches {ref!r}")
