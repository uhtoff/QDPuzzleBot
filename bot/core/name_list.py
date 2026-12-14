"""Splitting one typed line into several names, for the create commands that take
a list (`!p A, B, C`, `!add_mini A, B`). Pure text: no Discord, no database.

Design: docs/superpowers/specs/2026-12-13-name-lists-design.md. A line with a comma
in it is only ever a CANDIDATE list: the edge shows the parsed names back and asks
before creating anything, and offers the whole line as one name too, because a
name may contain a comma.
"""
from dataclasses import dataclass, field

# Most names one line may create. A guess, not a ruling: it stops a pasted
# paragraph being read as fifty puzzles.
MAX_NAMES = 20


@dataclass
class NameList:
    """What a typed line parses to.

    names: the distinct names, in the order typed (empty unless is_list).
    repeats: names typed more than once, each listed once, in the order of
        their first repeat (the first spelling is the one kept in names).
    """
    raw: str
    names: list[str] = field(default_factory=list)
    repeats: list[str] = field(default_factory=list)
    # The one name when this is not a list: the line exactly as typed, unless it
    # is a single quoted name with a comma in it ("Hello, World"), which is that
    # name without its quotes.
    single: str = ""

    @property
    def is_list(self) -> bool:
        """Two or more distinct names. Otherwise the line is ONE name, exactly
        as typed (so a trailing or stray comma changes nothing)."""
        return len(self.names) >= 2

    @property
    def too_many(self) -> bool:
        return len(self.names) > MAX_NAMES


_OPENERS = {'"': '"', "\u201c": "\u201d"}      # straight, and the curly pair phones type


def _quoted_item(text: str, start: int):
    """If a quoted name that protects a comma starts at *start* (past any spaces)
    and runs to the next comma or the end, return (name, index after it), else
    None. Quotes only count when they do that job: `"Heroes"` (no comma inside)
    and `"Weird Al" Tribute` (text after the closing quote) are ordinary text,
    quotes and all, as they have always been."""
    i = start
    while i < len(text) and text[i].isspace():
        i += 1
    if i >= len(text) or text[i] not in _OPENERS:
        return None
    closer = _OPENERS[text[i]]
    j = text.find(closer, i + 1)
    while j != -1:
        k = j + 1
        while k < len(text) and text[k].isspace():
            k += 1
        if k == len(text) or text[k] == ",":
            inner = text[i + 1:j]
            return (inner, k) if "," in inner else None
        j = text.find(closer, j + 1)
    return None


def _items(text: str):
    """The comma-separated items of *text* as (name, was_quoted) pairs."""
    i = 0
    while i <= len(text):
        quoted = _quoted_item(text, i)
        if quoted is not None:
            name, end = quoted
            yield name, True
            i = end + 1
            continue
        end = text.find(",", i)
        if end == -1:
            end = len(text)
        yield text[i:end], False
        i = end + 1


def split_names(text: str) -> NameList:
    """Split *text* on commas into trimmed, non-empty names, keeping the first
    spelling of a name typed twice (compared without regard to case). A name in
    quotes keeps its commas: `"Hello, World", Alpha` is two names (user,
    2026-12-14: quotes should keep a name together)."""
    raw = text or ""
    names: list[str] = []
    repeats: list[str] = []
    seen: dict[str, str] = {}
    any_quoted = False
    for part, was_quoted in _items(raw):
        name = " ".join(part.split())
        if not name:
            continue
        any_quoted = any_quoted or was_quoted
        key = name.casefold()
        if key in seen:
            if seen[key] not in repeats:
                repeats.append(seen[key])
            continue
        seen[key] = name
        names.append(name)
    if len(names) < 2:
        # One name: as typed, or the quoted name itself when quotes protected it.
        single = names[0] if (any_quoted and names) else raw
        return NameList(raw=raw, single=single)
    return NameList(raw=raw, names=names, repeats=repeats, single=raw)
