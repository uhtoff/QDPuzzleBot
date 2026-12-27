"""Tab moves that wait (sheet engine stage 0).

A move the bot makes later is a row in ``sheet_moves`` (bot/store,
``SheetMovesDb``), worked by bot/cogs/sheet_moves.py once a minute. This module
holds the numbers: how long a solve move waits, and how long a failed one waits
before it is tried again. Pure: no Discord or Google imports.
"""
import datetime
import json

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
# The same row carries the old place's unfinished work: old_pages, the original
# tabs still to remove (see old_pages below).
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


def old_pages(row) -> list:
    """The original tab ids a stub row still has to remove from its
    spreadsheet, as strings; [] once the old place is clear (and for a row
    written before migration 089). Stored as a JSON list; a list is taken as it
    is, and anything unreadable counts as nothing to remove."""
    return list(old_prints(row))


def page_entries(prints: dict) -> list:
    """What a stub row stores in old_pages: {tab id: fingerprint of the tab from
    before it was copied} as a list old_prints reads back."""
    return [{"page": str(page), "was": was} for page, was in prints.items()]


def old_prints(row) -> dict:
    """{tab id: its fingerprint from before the copy} for the tabs old_pages
    names, in order. None where the row has no fingerprint (one written before
    2026-12-27 is a plain list of ids)."""
    raw = row.get("old_pages")
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, (list, tuple)):
        return {}
    pairs = [(entry.get("page"), entry.get("was")) if isinstance(entry, dict) else (entry, None)
             for entry in raw]
    return {str(page): was for page, was in pairs if str(page or "")}


def _naive_utc(at: datetime.datetime) -> datetime.datetime:
    if at.tzinfo is not None:
        return at.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return at


def hour_is_up(row, now: datetime.datetime) -> bool:
    """Whether a stub row's own time has come (its due_at, stored as naive
    UTC), as opposed to its being worked only to clear its old tabs."""
    due_at = row.get("due_at")
    return due_at is None or _naive_utc(due_at) <= _naive_utc(now)
