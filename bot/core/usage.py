"""Per-task usage labels (guild, hunt) read by metric chokepoints.

Labels are ids only, never names. A single ContextVar carries both so the pair
is set and restored atomically; asyncio.to_thread copies the context, so
worker threads see the caller's labels.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

NONE = "none"

_labels: ContextVar[tuple[str, str]] = ContextVar("usage_labels", default=(NONE, NONE))


def hunt_label(hunt: Any) -> str:
    """Hunt uid, or ``id:<row id>`` when the uid is empty; ``none`` for no hunt."""
    if hunt is None:
        return NONE
    return hunt.uid or f"id:{hunt.id}"


def hunt_row_label(row: Any) -> str:
    """Like :func:`hunt_label` for a hunt dict row (web layer): uid, else ``id:<id>``."""
    return row.get("uid") or f"id:{row['id']}"


def _guild_label(guild: Any) -> str:
    if guild is None:
        return NONE
    return str(getattr(guild, "id", guild)) or NONE


def _hunt_arg(hunt: Any) -> str:
    return (hunt or NONE) if isinstance(hunt, str) else hunt_label(hunt)


def set_current(guild: Any = None, hunt: Any = None) -> None:
    """Set labels for the rest of the current task/context (no token to reset)."""
    _labels.set((_guild_label(guild), _hunt_arg(hunt)))


def set_guild(guild: Any) -> None:
    """Set only the guild label, keeping any hunt already set in this context."""
    _labels.set((_guild_label(guild), _labels.get()[1]))


@contextmanager
def usage_context(guild: Any = None, hunt: Any = None) -> Iterator[None]:
    token = _labels.set((_guild_label(guild), _hunt_arg(hunt)))
    try:
        yield
    finally:
        _labels.reset(token)


def current_labels() -> tuple[str, str]:
    return _labels.get()
