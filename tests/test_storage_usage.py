import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.core import metrics, storage_usage


def _write(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def test_dir_usage_totals_nested_files(tmp_path):
    _write(tmp_path / "a.bin", 10)
    _write(tmp_path / "sub" / "b.bin", 200)
    _write(tmp_path / "sub" / "deep" / "c.bin", 3000)
    assert storage_usage.dir_usage(str(tmp_path)) == (3210, 3)


def test_dir_usage_does_not_follow_symlinks(tmp_path):
    outside = tmp_path / "outside"
    _write(outside / "big.bin", 100000)
    tree = tmp_path / "tree"
    _write(tree / "a.bin", 7)
    os.symlink(outside / "big.bin", tree / "link.bin")
    os.symlink(outside, tree / "linkdir")
    assert storage_usage.dir_usage(str(tree)) == (7, 1)


def test_dir_usage_tolerates_entry_vanishing(tmp_path):
    _write(tmp_path / "a.bin", 5)
    _write(tmp_path / "gone.bin", 999)
    _write(tmp_path / "c.bin", 11)

    class Proxy:
        def __init__(self, entry):
            self._e = entry

        def __getattr__(self, name):
            if name == "stat" and self._e.name == "gone.bin":
                def boom(**kw):
                    raise FileNotFoundError("vanished")
                return boom
            return getattr(self._e, name)

    real_scandir = os.scandir

    class Ctx:
        def __init__(self, p):
            self._it = real_scandir(p)

        def __enter__(self):
            return (Proxy(e) for e in self._it.__enter__())

        def __exit__(self, *a):
            return self._it.__exit__(*a)

    with patch("bot.core.storage_usage.os.scandir", Ctx):
        assert storage_usage.dir_usage(str(tmp_path)) == (16, 2)


def _factory(row):
    cursor = MagicMock()
    cursor.fetchone.return_value = row
    return lambda: cursor, cursor


def test_db_size_bytes_reads_row_and_closes():
    factory, cursor = _factory({"d": 1000, "i": 200})
    assert storage_usage.db_size_bytes(factory) == (1000, 200)
    cursor.close.assert_called_once()
    assert "information_schema.tables" in cursor.execute.call_args.args[0]


def test_db_size_bytes_none_is_zero():
    factory, _ = _factory({"d": None, "i": None})
    assert storage_usage.db_size_bytes(factory) == (0, 0)


@pytest.fixture
def gauges():
    """Reset the storage gauges to a known state around each test."""
    for comp in ("data", "index"):
        metrics.DB_SIZE_BYTES.labels(component=comp).set(-1)
    metrics.MEDIA_BYTES.set(-1)
    metrics.MEDIA_FILES.set(-1)


def _val(g):
    return g._value.get()


async def test_measure_once_media_unset_leaves_media_gauges(gauges):
    with patch.object(storage_usage, "db_size_bytes", return_value=(11, 22)), \
            patch.object(storage_usage.config, "web_archive_media_dir", ""):
        await storage_usage.measure_once()
    assert _val(metrics.DB_SIZE_BYTES.labels(component="data")) == 11
    assert _val(metrics.DB_SIZE_BYTES.labels(component="index")) == 22
    assert _val(metrics.MEDIA_BYTES) == -1
    assert _val(metrics.MEDIA_FILES) == -1


async def test_measure_once_missing_dir_skips(gauges, tmp_path):
    with patch.object(storage_usage, "db_size_bytes", return_value=(1, 2)), \
            patch.object(storage_usage.config, "web_archive_media_dir", str(tmp_path / "nope")):
        await storage_usage.measure_once()
    assert _val(metrics.MEDIA_BYTES) == -1


async def test_measure_once_db_failure_does_not_block_media(gauges, tmp_path, caplog):
    _write(tmp_path / "a.bin", 40)
    _write(tmp_path / "s" / "b.bin", 2)
    with patch.object(storage_usage, "db_size_bytes", side_effect=RuntimeError("db down")), \
            patch.object(storage_usage.config, "web_archive_media_dir", str(tmp_path)), \
            caplog.at_level("WARNING"):
        await storage_usage.measure_once()
    assert _val(metrics.MEDIA_BYTES) == 42
    assert _val(metrics.MEDIA_FILES) == 2
    assert _val(metrics.DB_SIZE_BYTES.labels(component="data")) == -1
    assert "db down" in caplog.text or "database" in caplog.text.lower()


async def test_measure_once_media_failure_does_not_block_db(gauges, tmp_path):
    with patch.object(storage_usage, "db_size_bytes", return_value=(5, 6)), \
            patch.object(storage_usage, "dir_usage", side_effect=RuntimeError("disk")), \
            patch.object(storage_usage.config, "web_archive_media_dir", str(tmp_path)):
        await storage_usage.measure_once()
    assert _val(metrics.DB_SIZE_BYTES.labels(component="data")) == 5


async def test_loop_measures_immediately_then_sleeps_and_propagates_cancel():
    once = AsyncMock()
    sleeper = AsyncMock(side_effect=asyncio.CancelledError)
    with patch.object(storage_usage, "measure_once", once), \
            patch.object(storage_usage.asyncio, "sleep", sleeper):
        with pytest.raises(asyncio.CancelledError):
            await storage_usage.run_storage_loop(interval=123.0)
    once.assert_awaited_once()
    sleeper.assert_awaited_once_with(123.0)


async def _run_setup_hook(enabled):
    import bot as bot_pkg

    loop_mock = MagicMock(return_value=object())
    with patch.object(bot_pkg, "load_extensions", AsyncMock()), \
            patch("bot.web.start_web", AsyncMock(return_value=None)), \
            patch.object(metrics, "install_discord_counter"), \
            patch.object(metrics, "install_guild_count_collector"), \
            patch.object(metrics, "start_metrics_server", MagicMock(return_value=object())), \
            patch.object(storage_usage, "run_storage_loop", loop_mock), \
            patch.object(bot_pkg.asyncio, "create_task", MagicMock(side_effect=lambda c: c)), \
            patch.object(bot_pkg.config, "metrics_enabled", enabled), \
            patch.object(bot_pkg.config, "development", False), \
            patch.object(bot_pkg.bot.tree, "sync", AsyncMock(return_value=[])):
        await bot_pkg.setup_hook()
    return loop_mock


async def test_setup_hook_starts_storage_loop_only_when_metrics_enabled():
    assert (await _run_setup_hook(True)).call_count == 1
    assert (await _run_setup_hook(False)).call_count == 0
