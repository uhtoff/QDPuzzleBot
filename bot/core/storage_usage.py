"""Periodic storage measurements: this bot's database size and file-store size.

Both are exported as gauges (see ``bot.core.metrics``). Each measurement is
independent, and nothing here may stop the bot: failures are logged and the
loop carries on.
"""

import asyncio
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from bot.core import metrics
from bot.utils import config

log = logging.getLogger(__name__)

_DB_SIZE_SQL = (
    "SELECT COALESCE(SUM(data_length), 0) AS d, COALESCE(SUM(index_length), 0) AS i "
    "FROM information_schema.tables WHERE table_schema = DATABASE()"
)


def db_size_bytes(cursor_factory: Callable[[], Any]) -> tuple[int, int]:
    """(data_bytes, index_bytes) of the connected database."""
    cursor = cursor_factory()
    try:
        cursor.execute(_DB_SIZE_SQL)
        row = cursor.fetchone() or {}
        return int(row.get("d") or 0), int(row.get("i") or 0)
    finally:
        cursor.close()


def dir_usage(path: str) -> tuple[int, int]:
    """(total_bytes, file_count) under *path*, not following symlinks.

    An entry that vanishes or errors mid-walk is skipped, never raised.
    """
    total = 0
    count = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            count += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return total, count


def _measure_db() -> None:
    from bot.store import mydb
    data, index = db_size_bytes(mydb.dict_cursor)
    metrics.DB_SIZE_BYTES.labels(component="data").set(data)
    metrics.DB_SIZE_BYTES.labels(component="index").set(index)


_missing_logged = False


def _measure_media() -> None:
    global _missing_logged
    media_dir = config.web_archive_media_dir
    if not media_dir:
        return
    if not Path(media_dir).is_dir():
        if not _missing_logged:
            log.warning("file store %r does not exist; skipping its size metric", media_dir)
            _missing_logged = True
        return
    total, count = dir_usage(media_dir)
    metrics.MEDIA_BYTES.set(total)
    metrics.MEDIA_FILES.set(count)


async def measure_once() -> None:
    """One round of both measurements; a failure in one never blocks the other."""
    for name, fn in (("database size", _measure_db), ("file store size", _measure_media)):
        try:
            await asyncio.to_thread(fn)
        except Exception:
            log.warning("storage metric (%s) failed", name, exc_info=True)


async def run_storage_loop(interval: float = 600.0) -> None:
    """Measure immediately, then every *interval* seconds, forever."""
    while True:
        await measure_once()
        await asyncio.sleep(interval)
