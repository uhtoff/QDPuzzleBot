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


# How often a person who has lines of their own gets one of them, where the
# kind of solve has any (user, 2026-12-26: "a 25/75 of personalised response if
# one exists"). Offered beside the pool they came up about one time in eleven,
# too rarely to notice.
PERSONAL_SHARE = 0.25


def choose_line(backsolved: bool, *, extra: Sequence[str] = (),
                picker: "Callable[[Sequence[str]], str] | None" = None,
                roll: "Callable[[], float] | None" = None) -> str:
    """One line for a full solve, or for a backsolve. `extra` is the solver's own
    lines for this kind of solve: when there are any, one of them is chosen
    PERSONAL_SHARE of the time and a line from the pool the rest. `picker`
    chooses from the lines offered (random.choice by default) and `roll` gives
    the number in [0, 1) the share is tested against (random.random by
    default); a test passes its own."""
    extra = list(extra)
    if extra and (roll or random.random)() < PERSONAL_SHARE:
        return (picker or random.choice)(extra)
    return (picker or random.choice)(list(BACKSOLVE_LINES if backsolved else SOLVE_LINES))
