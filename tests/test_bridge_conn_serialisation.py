"""Concurrent bridge lookups must never use one MySQL connection from two threads.

`_lookup_puzzle_channel` runs via `asyncio.to_thread` straight off the `on_message`
listener (one asyncio Task per invocation, default multi-worker executor), and the
60s `_refresh_loop` fires `_load_puzzle_channels` on a worker thread too. A
mysql-connector connection shared across threads previously caused a SIGABRT
heap-corruption crash. That used to be prevented by a module lock around a
dedicated connection; since 2026-11-30 `bridge_channels_conn` is an alias of the
per-thread `mydb`, so each worker uses its own connection and no lock is needed.
These tests drive a real MySQLReconnector (with `mysql.connector.connect` faked)
and check that no fake connection is ever entered by two threads at once.
"""
import asyncio
import threading
import time
from unittest.mock import patch

from bot.store import MySQLReconnector


class _FakeCursor:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, *args, **kwargs):
        time.sleep(0.02)  # widen the window a racing thread could enter

    def fetchall(self):
        return [{"channel_id": 100}, {"channel_id": 101}]

    def fetchone(self):
        return None

    def close(self):
        self._conn.leave()


class _FakeConn:
    """A connection that records how many threads are inside it at once."""

    def __init__(self, registry):
        self._registry = registry
        self.active = 0
        self.max_active = 0

    def ping(self, **kwargs):
        pass

    def cursor(self, *args, **kwargs):
        with self._registry.guard:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.02)
        return _FakeCursor(self)

    def leave(self):
        with self._registry.guard:
            self.active -= 1


class _Registry:
    def __init__(self):
        self.guard = threading.Lock()  # protects the fakes' own counters only
        self.conns: list[_FakeConn] = []

    def connect(self, **cfg):
        with self.guard:
            conn = _FakeConn(self)
            self.conns.append(conn)
        return conn


def _reconnector():
    return MySQLReconnector(host="localhost", user="u", password="p", database="d",
                            charset="utf8mb4")


async def test_concurrent_lookups_never_share_a_connection():
    from bot.cogs.bridge import MessageBridge
    reg = _Registry()
    with patch("mysql.connector.connect", side_effect=reg.connect), \
         patch("bot.store.bridge_channels_conn", _reconnector()):
        await asyncio.gather(*[
            asyncio.to_thread(MessageBridge._lookup_puzzle_channel, cid)
            for cid in (1, 2, 3, 4)
        ])
    assert reg.conns, "every lookup should have used a connection"
    assert max(c.max_active for c in reg.conns) == 1, "two threads used one connection at once"


async def test_refresh_and_lookup_never_share_a_connection():
    from bot.cogs.bridge import MessageBridge
    reg = _Registry()
    with patch("mysql.connector.connect", side_effect=reg.connect), \
         patch("bot.store.bridge_channels_conn", _reconnector()):
        await asyncio.gather(
            asyncio.to_thread(MessageBridge._load_puzzle_channels),
            asyncio.to_thread(MessageBridge._lookup_puzzle_channel, 7),
            asyncio.to_thread(MessageBridge._load_puzzle_channels),
            asyncio.to_thread(MessageBridge._lookup_puzzle_channel, 8),
        )
    assert max(c.max_active for c in reg.conns) == 1, "refresh and lookup overlapped on one connection"


async def test_lookup_still_returns_its_result_and_load_still_maps_rows():
    from bot.cogs.bridge import MessageBridge
    reg = _Registry()
    with patch("mysql.connector.connect", side_effect=reg.connect), \
         patch("bot.store.bridge_channels_conn", _reconnector()):
        assert await asyncio.to_thread(MessageBridge._lookup_puzzle_channel, 1) is False
        assert await asyncio.to_thread(MessageBridge._load_puzzle_channels) == {100, 101}
