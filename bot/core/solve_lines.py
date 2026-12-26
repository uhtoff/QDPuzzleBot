"""The lines a solve is announced with: one pool for an ordinary full solve,
one for a backsolve, and the chooser. Edit the lines here.

A line is plain text (no Discord markdown, no emoji): the same line goes in the
puzzle channel's embed and in a toast on the dashboard. Only a full solve or a
backsolve gets one; partial, changed, added and removed answers keep their
fixed wording (bot/core/notifier.py), and so does anything another team can
see.

Extra lines for particular people are not here: they are the top-level
`solve_lines_by_user` key of config.json (Discord user id -> list of lines),
and may be chosen, beside the pool, when that person solves or backsolves.
"""
import random
from typing import Callable, Sequence

# An ordinary full solve.
SOLVE_LINES = (
    "Great work!",
    "Lovely stuff.",
    "Nicely done.",
    "That's the one.",
    "Another one bites the dust.",
    "Cracking solve.",
    "Top marks.",
    "Splendid. On to the next.",
    "Well, that went rather well.",
    "Good show, everyone.",
)

# A backsolve: the answer worked out from where it is used, not from the puzzle.
BACKSOLVE_LINES = (
    "Couldn't be bothered actually solving the puzzle?",
    "Why solve it forwards when you can solve it backwards?",
    "Solving it properly is so last year.",
    "The setters spent weeks on that, you know.",
    "Reading the puzzle is optional, apparently.",
    "An answer is an answer. We won't ask how.",
    "Working it out the hard way is overrated anyway.",
    "Bold of you to skip the actual puzzle.",
    "Somewhere, a puzzle sits unread and a little hurt.",
    "Right answer, questionable methods.",
)


def choose_line(backsolved: bool, *, extra: Sequence[str] = (),
                picker: "Callable[[Sequence[str]], str] | None" = None) -> str:
    """One line for a full solve, or for a backsolve. `extra` is the solver's own
    lines, offered beside the pool. `picker` chooses from the lines offered
    (random.choice by default; a test passes its own, or a seeded
    random.Random(n).choice)."""
    pool = list(BACKSOLVE_LINES if backsolved else SOLVE_LINES) + list(extra)
    return (picker or random.choice)(pool)
