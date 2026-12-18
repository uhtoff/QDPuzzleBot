"""Pure rules for a puzzle's given answers (a pasted list the puzzle hands out).

No Discord, no database. Callers persist what these return.
"""
import re
from dataclasses import dataclass
import unicodedata
from typing import Sequence

from bot.core.answers import AnswerTooLong, normalize_answer
from bot.store.answer_data import AnswerData
from bot.store.puzzle_data import PuzzleData

# A guess, not a ruling: no one has said how long a pasted list can sensibly be.
MAX_GIVEN_PER_PASTE = 200


class TooManyGiven(ValueError):
    """A paste with more items than MAX_GIVEN_PER_PASTE, refused whole."""

    def __init__(self, count: int) -> None:
        super().__init__(f"That paste has {count} given answers; the most at once is "
                         f"{MAX_GIVEN_PER_PASTE}.")
        self.count = count


class GivenOnMini(ValueError):
    """Given answers asked of a mini; only a puzzle that is not a mini holds them."""


class GivenTooLong(AnswerTooLong):
    """An AnswerTooLong from a paste, carrying the offending item (normalised)."""

    def __init__(self, item: str) -> None:
        super().__init__(len(item))
        self.item = item


def parse_given(text: str) -> list[str]:
    """Split a paste into normalised given answers: one per line, or comma-separated
    within a line. '/' is never a separator and there is no quoting rule. Repeats
    are kept for the caller to ask about. GivenTooLong (an AnswerTooLong naming the
    item) / TooManyGiven refuse the whole paste."""
    items: list[str] = []
    for line in text.splitlines():
        pieces = line.split(",") if "," in line else [line]
        for piece in pieces:
            try:
                answer = normalize_answer(piece)
            except AnswerTooLong:
                raise GivenTooLong(piece.strip().upper()) from None
            if answer:
                items.append(answer)
    if len(items) > MAX_GIVEN_PER_PASTE:
        raise TooManyGiven(len(items))
    return items


def given_key(text: str) -> str:
    """The comparison key: accents dropped, spacing collapsed, case ignored."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", stripped.strip()).casefold()


def duplicates(existing: Sequence[str], new: Sequence[str]) -> list[str]:
    """Each offending item of `new` once, as typed, in order of first offence: it
    matches something in `existing` or an earlier item of `new`."""
    seen = {given_key(t) for t in existing}
    reported: set[str] = set()
    out: list[str] = []
    for item in new:
        key = given_key(item)
        if key in seen:
            if key not in reported:
                reported.add(key)
                out.append(item)
        else:
            seen.add(key)
    return out


def without_duplicates(existing: Sequence[str], new: Sequence[str]) -> list[str]:
    """`new` minus anything in `existing` or repeated earlier; first spellings, in order."""
    seen = {given_key(t) for t in existing}
    out: list[str] = []
    for item in new:
        key = given_key(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def find_given(puzzle: PuzzleData, ref: str) -> AnswerData:
    """Find one given answer by its text, else by 1-based position. ValueError if
    the text matches more than one; LookupError if nothing matches."""
    rows = sorted(puzzle.given_answers or [], key=lambda r: r.position)
    needle = ref.strip().upper()
    hits = [r for r in rows if r.answer.strip().upper() == needle]
    if len(hits) > 1:
        raise ValueError(f"{ref!r} matches more than one given answer")
    if hits:
        return hits[0]
    if needle.isdigit() and 1 <= int(needle) <= len(rows):
        return rows[int(needle) - 1]
    raise LookupError(f"no given answer matches {ref!r}")


def find_given_by_text(puzzle: PuzzleData, text: str) -> AnswerData:
    """Find one given answer by its text alone (stripped, upper-cased), never by
    position. ValueError if two match; LookupError if none."""
    needle = text.strip().upper()
    hits = [r for r in puzzle.given_answers or [] if r.answer.strip().upper() == needle]
    if len(hits) > 1:
        raise ValueError(f"{text!r} matches more than one given answer")
    if not hits:
        raise LookupError(f"no given answer matches {text!r}")
    return hits[0]


@dataclass
class MiniAndGiven:
    mini: PuzzleData
    answer: AnswerData


class DuplicateGiven(ValueError):
    """The words name a mini and then text that is on the given list more than
    once, so no one answer is meant. `text` is that answer, upper-cased."""

    def __init__(self, text: str):
        super().__init__(f"{text!r} is on the given list more than once")
        self.text = text


def split_mini_and_given(
    words: Sequence[str], minis: Sequence[PuzzleData], puzzle: PuzzleData
) -> MiniAndGiven | None:
    """Split typed words into 'a mini, then a given answer's exact text'. A mini is
    matched by name (case and runs of spaces ignored), else, for one all-digit word,
    by its 1-based number in `minis`. None when no split fits; the longest mini name
    wins when several do. Raises DuplicateGiven when no split fits only because
    the text after a mini is on the list more than once: the words can mean
    nothing else, so the caller says so rather than trying them as a group."""
    best: MiniAndGiven | None = None
    best_len = -1
    duplicate: str | None = None
    for cut in range(1, len(words)):
        run = " ".join(" ".join(words[:cut]).split())
        rest = " ".join(words[cut:])
        if not rest.strip():
            continue
        mini = next((m for m in minis if " ".join(m.name.split()).casefold() == run.casefold()), None)
        if mini is None and cut == 1 and run.isascii() and run.isdigit() and 1 <= int(run) <= len(minis):
            mini = minis[int(run) - 1]
        if mini is None:
            continue
        try:
            answer = find_given_by_text(puzzle, rest)
        except ValueError:
            duplicate = duplicate or rest.strip().upper()
            continue
        except LookupError:
            continue
        if len(run) > best_len:
            best, best_len = MiniAndGiven(mini, answer), len(run)
    if best is None and duplicate is not None:
        raise DuplicateGiven(duplicate)
    return best
