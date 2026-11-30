"""Prometheus metric definitions and the localhost metrics server.

Labels are ids only (see ``bot.core.usage``), never names. Counting is
in-memory; metric objects are module-level and registered once on the default
registry. Nothing here may stop the bot: bind failures are logged and ignored.
"""

import asyncio
import logging
import time
from typing import Any

import discord
from prometheus_client import Counter, Gauge, Histogram, start_http_server

from bot.core import usage

log = logging.getLogger(__name__)

GOOGLE_REQUESTS = Counter(
    "puzzbot_google_requests_total",
    "Google API requests.",
    ["guild", "hunt", "api", "outcome"],
)
GOOGLE_RETRY_SECONDS = Counter(
    "puzzbot_google_retry_seconds_total",
    "Seconds spent sleeping in Google API retry back-off.",
    ["guild", "hunt"],
)
DB_QUERIES = Counter("puzzbot_db_queries_total", "Database queries.", ["guild", "hunt"])
DB_QUERY_SECONDS = Histogram("puzzbot_db_query_seconds", "Database query duration.")
DB_CONNECTIONS = Gauge("puzzbot_db_connections_open", "Open database connections.")
DISCORD_REQUESTS = Counter(
    "puzzbot_discord_requests_total",
    "Discord REST requests.",
    ["guild", "outcome"],
)
WEB_REQUESTS = Counter(
    "puzzbot_web_requests_total",
    "Web dashboard requests.",
    ["guild", "hunt", "route", "status"],
)
WEB_REQUEST_SECONDS = Histogram(
    "puzzbot_web_request_seconds",
    "Web dashboard request duration.",
    ["route"],
)
ACTIVITY_EVENTS = Counter(
    "puzzbot_activity_events_total",
    "Hunt activity events.",
    ["guild", "hunt", "kind"],
)


def labels() -> dict[str, str]:
    """The ``guild``/``hunt`` label pair for the current usage context."""
    guild, hunt = usage.current_labels()
    return {"guild": guild, "hunt": hunt}


async def start_metrics_server(
    port: int, *, retry_for: float = 60.0, interval: float = 2.0
) -> bool:
    """Bind the metrics endpoint on 127.0.0.1, retrying while the port is busy.

    The old process may still hold the port during a restart, so keep trying
    for ``retry_for`` seconds. Never raises; returns whether it bound.
    """
    deadline = time.monotonic() + retry_for
    last_error: Exception | None = None
    while True:
        try:
            await asyncio.to_thread(start_http_server, port, addr="127.0.0.1")
            log.info("metrics server listening on 127.0.0.1:%s", port)
            return True
        except OSError as e:
            last_error = e
        except Exception:
            log.exception("metrics server failed to start")
            return False
        if time.monotonic() >= deadline:
            break
        await asyncio.sleep(interval)
    log.warning("metrics server could not bind 127.0.0.1:%s: %s", port, last_error)
    return False


_RATE_LIMIT_PREFIXES = (
    "We are being rate limited.",
    "Global rate limit has been hit.",
)


class RateLimitCounter(logging.Filter):
    """Count discord.py's internally retried 429s from its log records.

    Matches on the unformatted ``record.msg``; never suppresses a record.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str) and record.msg.startswith(_RATE_LIMIT_PREFIXES):
                DISCORD_REQUESTS.labels(guild=usage.current_labels()[0], outcome="429").inc()
        except Exception:
            log.debug("rate-limit counting failed", exc_info=True)
        return True


def install_discord_counter(http_client: Any) -> None:
    """Count Discord REST requests by guild and outcome. Idempotent."""
    if getattr(http_client, "_puzzbot_counted", False):
        return
    original = http_client.request

    async def request(route: Any, *args: Any, **kwargs: Any) -> Any:
        guild_id = getattr(route, "guild_id", None)
        guild = str(guild_id) if guild_id is not None else usage.current_labels()[0]
        try:
            result = await original(route, *args, **kwargs)
        except discord.HTTPException as e:
            DISCORD_REQUESTS.labels(guild=guild, outcome=str(e.status)).inc()
            raise
        except BaseException:
            DISCORD_REQUESTS.labels(guild=guild, outcome="error").inc()
            raise
        DISCORD_REQUESTS.labels(guild=guild, outcome="ok").inc()
        return result

    http_client.request = request
    http_client._puzzbot_counted = True
    http_logger = logging.getLogger("discord.http")
    if not any(isinstance(f, RateLimitCounter) for f in http_logger.filters):
        http_logger.addFilter(RateLimitCounter())
