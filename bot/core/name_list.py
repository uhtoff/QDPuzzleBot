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

    @property
    def is_list(self) -> bool:
        """Two or more distinct names. Otherwise the line is ONE name, exactly
        as typed (so a trailing or stray comma changes nothing)."""
        return len(self.names) >= 2

    @property
    def too_many(self) -> bool:
        return len(self.names) > MAX_NAMES


def split_names(text: str) -> NameList:
    """Split *text* on commas into trimmed, non-empty names, keeping the first
    spelling of a name typed twice (compared without regard to case)."""
    raw = text or ""
    names: list[str] = []
    repeats: list[str] = []
    seen: dict[str, str] = {}
    for part in raw.split(","):
        name = " ".join(part.split())
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            if seen[key] not in repeats:
                repeats.append(seen[key])
            continue
        seen[key] = name
        names.append(name)
    if len(names) < 2:
        return NameList(raw=raw)
    return NameList(raw=raw, names=names, repeats=repeats)
