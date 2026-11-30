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
