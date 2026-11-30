import asyncio
import socket
import urllib.request

import pytest

from bot.core import metrics, usage


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def _get(port: int) -> str:
    def fetch() -> str:
        return urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics").read().decode()

    return await asyncio.to_thread(fetch)


async def test_server_binds_and_serves():
    port = _free_port()
    assert await metrics.start_metrics_server(port, retry_for=0)
    assert "puzzbot_db_queries_total" in await _get(port)


async def test_busy_port_retries_then_binds():
    port = _free_port()
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", port))
    blocker.listen()
    asyncio.get_running_loop().call_later(0.3, blocker.close)
    assert await metrics.start_metrics_server(port, retry_for=3, interval=0.1)


async def test_busy_port_gives_up_without_raising(caplog):
    port = _free_port()
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", port))
    blocker.listen()
    try:
        assert await metrics.start_metrics_server(port, retry_for=0.3, interval=0.1) is False
    finally:
        blocker.close()
    assert "metrics" in caplog.text.lower()


@pytest.mark.parametrize("guild,hunt", [(123, "k3f9qa"), (456, "zz")])
async def test_labels_follow_usage_context(guild, hunt):
    with usage.usage_context(guild=guild, hunt=hunt):
        assert metrics.labels() == {"guild": str(guild), "hunt": hunt}
    assert metrics.labels() == {"guild": "none", "hunt": "none"}


async def test_setup_hook_survives_metrics_setup_failure(caplog):
    """A metrics install error is logged and setup_hook still reaches the
    command-tree sync that follows it."""
    from unittest.mock import AsyncMock, patch

    import bot as bot_pkg

    sync = AsyncMock(return_value=[])
    with patch.object(bot_pkg, "load_extensions", AsyncMock()), \
            patch("bot.web.start_web", AsyncMock(return_value=None)), \
            patch.object(metrics, "install_discord_counter", side_effect=RuntimeError("boom")), \
            patch.object(bot_pkg.config, "development", False), \
            patch.object(bot_pkg.bot.tree, "sync", sync), \
            caplog.at_level("ERROR"):
        await bot_pkg.setup_hook()
    sync.assert_awaited_once()
    assert "Metrics setup failed" in caplog.text
