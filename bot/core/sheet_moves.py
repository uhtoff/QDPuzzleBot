"""Tab moves that wait (sheet engine stage 0).

A move the bot makes later is a row in ``sheet_moves`` (bot/store,
``SheetMovesDb``), worked by bot/cogs/sheet_moves.py once a minute. This module
holds the numbers: how long a solve move waits, and how long a failed one waits
before it is tried again. Pure: no Discord or Google imports.
"""
import datetime

from bot.utils import config

# sheet_moves.kind: a solved tab going to the hunt's solved spreadsheet.
SOLVE = "solve"
# Rows written already done (stage 3): a tab brought back from the solved
# spreadsheet by an unsolve, and a tab moved between files. With SOLVE these are
# the rows that say where an old address went (ADDRESS_KINDS).
UNSOLVE = "unsolve"
MOVE = "move"
ADDRESS_KINDS = (SOLVE, UNSOLVE, MOVE)
# The note left in the old place by a move that is not a solve move. Pending
# until the worker removes it; its from_sheet_id / from_page_id name the stub.
STUB = "stub"

SOLVE_MOVE_DELAY = datetime.timedelta(minutes=15)
STUB_LIFE = datetime.timedelta(minutes=60)
_RETRY_STEP = datetime.timedelta(minutes=5)
_RETRY_CAP = datetime.timedelta(minutes=60)
# A move that has failed this many times is given up (cancelled, logged): its tab
# has most likely been deleted by hand, and nothing will ever make it movable.
MAX_ATTEMPTS = 12


def solve_move_delay() -> datetime.timedelta:
    """How long a solved tab stays where it is before it moves to the solved
    spreadsheet: 15 minutes (user, 2026-12-24), so people still in the sheet
    keep a working link. ``solve_move_delay_minutes`` in config.json overrides
    it (the test site uses a short one for hand-testing); anything that is not
    a number of minutes >= 0 is ignored."""
    return _minutes_from_config("solve_move_delay_minutes", SOLVE_MOVE_DELAY)


def _minutes_from_config(key: str, default: datetime.timedelta) -> datetime.timedelta:
    minutes = getattr(config, key, None)
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes < 0:
        return default
    return datetime.timedelta(minutes=minutes)


def stub_life() -> datetime.timedelta:
    """How long a stub stays in a tab's old place: an hour (user, 2026-12-24).
    ``stub_minutes`` in config.json overrides it, for hand-testing; anything
    that is not a number of minutes >= 0 is ignored."""
    return _minutes_from_config("stub_minutes", STUB_LIFE)


def retry_gap(attempts: int) -> datetime.timedelta:
    """How long to wait after a failed try, given how many failed before it:
    5 minutes, then 10, 15, ... up to an hour. A quota error is not then hit
    again every minute, and a move that can never work costs one call an hour."""
    return min(_RETRY_STEP * (max(int(attempts), 0) + 1), _RETRY_CAP)
