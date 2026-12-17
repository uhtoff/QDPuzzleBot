"""Pure rules for a puzzle's given answers (a pasted list the puzzle hands out).

No Discord, no database. Callers persist what these return.
"""
import re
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
