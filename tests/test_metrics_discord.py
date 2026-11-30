"""Discord REST request counting (load monitoring, task 4)."""
import asyncio
import inspect
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import discord.http
import pytest
from prometheus_client import REGISTRY

from bot.core import metrics, usage


def sample(**labels):
    return REGISTRY.get_sample_value("puzzbot_discord_requests_total", labels) or 0.0


def _route(guild_id=None):
    if guild_id is None:
        return discord.http.Route("GET", "/channels/{channel_id}", channel_id=1)
    return discord.http.Route("GET", "/guilds/{guild_id}/roles", guild_id=guild_id)


async def test_request_counted_by_route_guild():
    http = SimpleNamespace(request=AsyncMock(return_value={"x": 1}))
    metrics.install_discord_counter(http)
    before = sample(guild="55", outcome="ok")
    assert await http.request(_route(55)) == {"x": 1}
    assert sample(guild="55", outcome="ok") == before + 1


async def test_guild_falls_back_to_usage_context():
    http = SimpleNamespace(request=AsyncMock(return_value={}))
    metrics.install_discord_counter(http)
    before = sample(guild="777", outcome="ok")
    other = sample(guild="none", outcome="ok")
    with usage.usage_context(777):
        await http.request(_route())
    assert sample(guild="777", outcome="ok") == before + 1
    assert sample(guild="none", outcome="ok") == other


async def test_http_exception_reraised_and_counted():
    resp = MagicMock(status=403, reason="Forbidden")
    exc = discord.HTTPException(resp, "x")
    http = SimpleNamespace(request=AsyncMock(side_effect=exc))
    metrics.install_discord_counter(http)
    before = sample(guild="56", outcome="403")
    with pytest.raises(discord.HTTPException) as ei:
        await http.request(_route(56))
    assert ei.value is exc
    assert sample(guild="56", outcome="403") == before + 1


async def test_other_exception_counted_as_error():
    http = SimpleNamespace(request=AsyncMock(side_effect=RuntimeError("boom")))
    metrics.install_discord_counter(http)
    before = sample(guild="57", outcome="error")
    with pytest.raises(RuntimeError):
        await http.request(_route(57))
    assert sample(guild="57", outcome="error") == before + 1


async def test_cancellation_reraised_and_not_counted_as_error():
    http = SimpleNamespace(request=AsyncMock(side_effect=asyncio.CancelledError()))
    metrics.install_discord_counter(http)
    before = sample(guild="59", outcome="error")
    with pytest.raises(asyncio.CancelledError):
        await http.request(_route(59))
    assert sample(guild="59", outcome="error") == before


async def test_install_is_idempotent():
    inner = AsyncMock(return_value={})
    http = SimpleNamespace(request=inner)
    metrics.install_discord_counter(http)
    first = http.request
    metrics.install_discord_counter(http)
    assert http.request is first
    before = sample(guild="58", outcome="ok")
    await http.request(_route(58))
    assert sample(guild="58", outcome="ok") == before + 1
    inner.assert_awaited_once()


_LITERALS = [
    "We are being rate limited. %s %s responded with 429. Retrying in %.2f seconds.",
    "We are being rate limited. %s %s responded with 429. Timeout of %.2f was too long, erroring instead.",
    "Global rate limit has been hit. Retrying in %.2f seconds.",
]


def test_discord_py_still_uses_the_expected_429_wording():
    src = inspect.getsource(discord.http)
    for literal in _LITERALS:
        assert literal in src


def test_rate_limit_log_records_counted_and_not_suppressed():
    metrics.install_discord_counter(SimpleNamespace(request=AsyncMock()))
    logger = logging.getLogger("discord.http")
    before = sample(guild="none", outcome="429")
    logger.warning(_LITERALS[0], "GET", "/x", 1.5)
    logger.warning(_LITERALS[1], "GET", "/x", 99.0)
    logger.warning(_LITERALS[2], 1.5)
    logger.warning("something unrelated %s", "x")
    assert sample(guild="none", outcome="429") == before + 3


def test_rate_limit_filter_uses_usage_guild_and_returns_true():
    metrics.install_discord_counter(SimpleNamespace(request=AsyncMock()))
    before = sample(guild="888", outcome="429")
    with usage.usage_context(888):
        logging.getLogger("discord.http").warning(_LITERALS[2], 2.0)
    assert sample(guild="888", outcome="429") == before + 1
    f = [f for f in logging.getLogger("discord.http").filters if isinstance(f, metrics.RateLimitCounter)]
    assert len(f) == 1  # installed once despite repeated installs
    rec = logging.LogRecord("discord.http", logging.INFO, "", 0, "other", (), None)
    assert f[0].filter(rec) is True
