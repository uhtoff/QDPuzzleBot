"""The pure answer seam: every answer write goes through here.

Keeps ``puzzle.solution`` (the derived display string), ``solved`` and the
expected-answer count consistent with each other. Pure: no DB, Discord or sheets
calls, and it never commits. Callers persist ``puzzle.answers`` when
``puzzle.answers_dirty`` is set.

One entry, one answer (user decision, 2026-11-26): a '/' typed in an answer is
part of it (``AC/DC``, ``1/2``, ``N/A``); several answers come only from
separate entries. The rows are the truth: ``puzzle.solution`` is derived from
them (joined with '/' in position order) and is never split back into answers.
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


# The widest answer the store holds: puzzle_answers.answer is VARCHAR(250)
# (migrations/064_puzzle_answers.sql). The one place the limit lives.
MAX_ANSWER_LENGTH = 250


class AnswerTooLong(ValueError):
    """An answer longer than MAX_ANSWER_LENGTH, refused before any change."""

    def __init__(self, length: int) -> None:
        super().__init__(f"That answer is {length} characters; an answer can be at most "
                         f"{MAX_ANSWER_LENGTH} characters.")
        self.length = length


def ordinal(n: int) -> str:
    """English ordinal: 1st 2nd 3rd 4th ... 11th 12th 13th ... 21st 22nd ..."""
    if n % 100 in (11, 12, 13):
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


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


def normalize_answer(text: Optional[str]) -> str:
    """One typed answer: stripped and upper-cased, never split ('' for empty).
    AnswerTooLong past MAX_ANSWER_LENGTH: every writer normalises its text
    before it changes anything, so this is the length guard for all of them."""
    answer = (text or "").strip().upper()
    if len(answer) > MAX_ANSWER_LENGTH:
        raise AnswerTooLong(len(answer))
    return answer


# Stored solutions known to be ONE answer containing '/', by the HEX of their
# exact UTF-8 bytes -- the same list as migrations 065/066 (live audit,
# 2026-11-26: Spacewalk - meta and the five Ocarina 'Barrier' puzzles).
_WHOLE_ANSWER_HEX = frozenset({
    "282FE29795E383AEE29795292F",
    "602F2F2F2F205C2F205C5C2F5C2F202F205C2F2F60",
    "605C2F2F2F2F5C2F5C205C202F2F202F5C2F5C60",
    "605C2F2F2F5C2F5C5C5C5C5C2F5C2F5C2F5C5C5C2F60",
    "602F2F202F205C5C5C2F202F2060",
    "602F2F5C5C2F5C2F5C2F5C5C5C5C60",
})


def _legacy_rows_from_solution(text: Optional[str]) -> List[str]:
    """The backfill's (065) split rules, for a puzzle whose rows were never
    loaded: split on '/', strip, upper-case, drop empty pieces and the
    completion mark; a listed whole answer stays one. Never used on input."""
    if not text:
        return []
    if text.encode("utf-8").hex().upper() in _WHOLE_ANSWER_HEX:
        return [text.strip().upper()]
    out = []
    for frag in text.split("/"):
        frag = frag.strip().upper()
        if frag and frag != COMPLETE_MARK:
            out.append(frag)
    return out


def answer_count(puzzle: PuzzleData) -> int:
    """How many answers the puzzle has: its rows, or (never loaded) the legacy
    rows its solution would build. Pure: mutates nothing."""
    if puzzle.answers is not None:
        return len(puzzle.answers)
    return len(_legacy_rows_from_solution(puzzle.solution))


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
    """Return puzzle.answers, never None. The rows win: the solution string is
    re-derived from them on every write and never read back. Every store load
    hydrates the rows, so answers None is an in-memory object only; its rows are
    built from the solution by the backfill's rules, with a warning."""
    if puzzle.answers is None:
        logger.warning("puzzle %s: answers were never loaded; built rows from solution %r",
                       puzzle.id, puzzle.solution)
        fresh: List[AnswerData] = []
        _replace_by_position(puzzle, fresh, _legacy_rows_from_solution(puzzle.solution), None)
        _heal_count(puzzle, fresh)
        return fresh
    rows = puzzle.answers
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
        # A '/' can be part of one answer, so when any answer holds one the
        # answers are joined with ' / ' (user, 2026-11-26): FIG/APPLE + PEAR reads
        # "FIG/APPLE / PEAR", not FIG + APPLE + PEAR. Otherwise plain '/', as before.
        sep = " / " if any("/" in r.answer for r in rows) else "/"
        return sep.join(r.answer for r in rows)
    if puzzle.expected_answers == 0 and puzzle.solved:
        return COMPLETE_MARK
    return ""


def _append(rows: List[AnswerData], text: str, by: Optional[str]) -> Optional[str]:
    """Append ONE normalised answer; nothing for empty text or the completion
    mark. Returns the answer appended, or None."""
    answer = normalize_answer(text)
    if not answer or answer == COMPLETE_MARK:
        return None
    rows.append(_new_row(answer, max((r.position for r in rows), default=0) + 1, by))
    return answer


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
    typed = normalize_answer(text)
    if not is_declared(puzzle) or typed == COMPLETE_MARK:
        return None
    have = answer_count(puzzle) + (1 if typed else 0)
    if have < puzzle.expected_answers:
        return have, puzzle.expected_answers
    return None


def _finish(puzzle: PuzzleData, was_solved: bool) -> None:
    puzzle.solution = derive_solution(puzzle)
    puzzle.answers_dirty = True
    sync_status(puzzle, was_solved=was_solved)


def record_solve(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> Optional[str]:
    """Returns the answer appended (one entry, one answer), or None."""
    typed = normalize_answer(text)  # AnswerTooLong before any change
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    added = None
    if typed == COMPLETE_MARK and not rows:
        puzzle.expected_answers = 0
    else:
        added = _append(rows, text, by)
        puzzle.expected_answers = len(rows)
    puzzle.expected_answers_confirmed = True
    puzzle.solved = True
    _finish(puzzle, was_solved)
    return added


def record_partial(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> Optional[str]:
    """Returns the answer appended, or None."""
    normalize_answer(text)  # AnswerTooLong before any change
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    added = _append(rows, text, by)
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
    return added


def record_add(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> Optional[str]:
    """Returns the answer appended, or None."""
    normalize_answer(text)  # AnswerTooLong before any change
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    added = _append(rows, text, by)
    if was_solved:
        puzzle.expected_answers = len(rows)
    else:
        puzzle.solved = len(rows) >= puzzle.expected_answers
    _finish(puzzle, was_solved)
    return added


def record_change(puzzle: PuzzleData, text: str, *, by: Optional[str] = None) -> None:
    """Replace a puzzle's one answer (one entry, one answer): with no answers it
    adds one, with one it replaces its text (id, position and created_* kept).
    ValueError, before any change, for empty text or several answers -- those
    take one back and add one, or edit it by id."""
    answer = normalize_answer(text)
    if not answer:
        raise ValueError("a change must give an answer")
    have = answer_count(puzzle)
    if have > 1:
        raise ValueError(f"this puzzle has {have} answers; change one by id")
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    _replace_by_position(puzzle, rows, [answer], by)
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


def record_remove(puzzle: PuzzleData, answer_id: int) -> str:
    """Returns the text of the answer taken back."""
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    target = next((r for r in rows if r.id == answer_id), None)
    if target is None:
        raise LookupError(f"no answer with id {answer_id}")
    rows.remove(target)
    puzzle.solved = len(rows) >= puzzle.expected_answers
    _finish(puzzle, was_solved)
    return target.answer


def record_edit(puzzle: PuzzleData, answer_id: int, text: str) -> None:
    answer = normalize_answer(text)
    if not answer:
        raise ValueError("an edit must give an answer")
    was_solved = puzzle.solved
    rows = ensure_loaded(puzzle)
    target = next((r for r in rows if r.id == answer_id), None)
    if target is None:
        raise LookupError(f"no answer with id {answer_id}")
    target.answer = answer
    _finish(puzzle, was_solved)


def would_reopen_on_remove(puzzle: PuzzleData) -> bool:
    """Whether taking back one answer would drop a solved puzzle below its count
    (the count never changes on a remove). Pure: counts the rows (answer_count)
    and mutates nothing. A solved puzzle with no answers (the completion mark)
    has nothing to take back, so False."""
    have = answer_count(puzzle)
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
