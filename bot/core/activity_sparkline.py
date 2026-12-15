"""Squash a puzzle's 5-minute activity slots into sparkline bars.

Pure: the dashboard payload (bot/web/data.py:get_hunt_puzzles) calls it with the
slot rows and the puzzle's life span. Every puzzle gets bars spanning its whole
life, unlock -> now, so each has its own time scale. A bar is drawn by its
``peak``, the busiest 5-minute slot in it, against ``hunt_full_chat``, so a
burst keeps its height however old the puzzle is and however long its bars are.
"""
import datetime
import math

from bot.core.activity_slots import SLOT_MINUTES

MAX_BARS = 36

# The hunt's scale: chat in one slot that draws a full-height bar. It is the
# hunt's busiest tenth of slots with chat (live data 2026-12: 3 to 13 across
# hunts), so a quiet hunt's puzzles are not all drawn as flat lines. Until a
# hunt has MIN_SCALE_SAMPLES such slots it uses DEFAULT_FULL_CHAT, roughly the
# busiest tenth over all hunts. The default and the sample size are guesses.
FULL_CHAT_PERCENTILE = 0.9
DEFAULT_FULL_CHAT = 5
MIN_SCALE_SAMPLES = 30
MIN_FULL_CHAT = 2

Slot = tuple[datetime.datetime, int, bool]  # (slot_start, chat_count, sheet_edited)


def squash(slots: list[Slot], start: datetime.datetime, now: datetime.datetime,
           max_bars: int = MAX_BARS) -> dict:
    """``{"bar_minutes", "bars": [{"chat", "peak", "edited"}], "last_sheet_edit_at"}``.

    ``chat`` is the bar's total; ``peak`` the most chat in any one of its slots.

    Bar count is one per 5-minute slot of the span, at least 1 and at most
    ``max_bars``, so no bar is narrower than a slot and every slot lands in
    exactly one bar (by its start; slots outside [start, now) clamp to the ends).
    """
    span = max((now - start).total_seconds(), 0.0)
    n = max(1, min(max_bars, math.ceil(span / (SLOT_MINUTES * 60))))
    bars = [{"chat": 0, "peak": 0, "edited": False} for _ in range(n)]
    last_edit = None
    for at, chat, edited in slots:
        offset = (at - start).total_seconds()
        i = int(offset / span * n) if span else 0
        bar = bars[min(max(i, 0), n - 1)]
        bar["chat"] += chat
        bar["peak"] = max(bar["peak"], chat)
        if edited:
            bar["edited"] = True
            if last_edit is None or at > last_edit:
                last_edit = at
    return {"bar_minutes": span / 60 / n, "bars": bars, "last_sheet_edit_at": last_edit}


def hunt_full_chat(chat_counts: list[int]) -> int:
    """Chat in one slot that draws full height, from every slot of the hunt."""
    counts = sorted(c for c in chat_counts if c > 0)
    if len(counts) < MIN_SCALE_SAMPLES:
        return DEFAULT_FULL_CHAT
    rank = math.ceil(FULL_CHAT_PERCENTILE * len(counts))  # nearest rank
    return max(MIN_FULL_CHAT, counts[rank - 1])
