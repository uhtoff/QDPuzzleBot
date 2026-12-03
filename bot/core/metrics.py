"""Prometheus metric definitions and the localhost metrics server.

Labels are ids only (see ``bot.core.usage``), never names. Counting is
in-memory; metric objects are module-level and registered once on the default
registry. Nothing here may stop the bot: bind failures are logged and ignored.
"""

import asyncio
import logging
import time
from collections.abc import Iterator
from typing import Any

import discord
from prometheus_client import REGISTRY, Counter, CollectorRegistry, Gauge, Histogram, start_http_server
from prometheus_client.core import GaugeMetricFamily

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
DB_CONNECTIONS = Gauge(
    "puzzbot_db_connections_open",
    "Open database connections. Connections held by threads that exit without "
    "close() are not decremented.",
)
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
DB_SIZE_BYTES = Gauge(
    "puzzbot_db_size_bytes",
    "Size of the bot's own database, by component (data/index).",
    ["component"],
)
MEDIA_BYTES = Gauge("puzzbot_media_bytes", "Total size of the bot's file store (web.archive_media_dir)")
MEDIA_FILES = Gauge("puzzbot_media_files", "Number of files in the bot's file store")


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
    Only sees records while the ``discord.http`` logger is at WARNING or lower.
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
        except Exception:
            # CancelledError is a BaseException: a cancelled request is not an error.
            DISCORD_REQUESTS.labels(guild=guild, outcome="error").inc()
            raise
        DISCORD_REQUESTS.labels(guild=guild, outcome="ok").inc()
        return result

    http_client.request = request
    http_client._puzzbot_counted = True
    http_logger = logging.getLogger("discord.http")
    if not any(isinstance(f, RateLimitCounter) for f in http_logger.filters):
        http_logger.addFilter(RateLimitCounter())


_GUILD_COUNT_NAME = "puzzbot_discord_guild_count"
_GUILD_COUNT_DOC = "Discord structure per guild: categories, channels (incl. categories), roles."


class GuildCountCollector:
    """Per-guild category/channel/role counts, read from the cache at scrape time.

    No API calls: ``guild.categories``/``channels``/``roles`` are discord.py's
    cached lists. ``channels`` includes categories, matching Discord's 500 cap.
    """

    def __init__(self, bot: Any) -> None:
        self._bot = bot

    def describe(self) -> list[GaugeMetricFamily]:
        return [GaugeMetricFamily(_GUILD_COUNT_NAME, _GUILD_COUNT_DOC, labels=["guild", "kind"])]

    def collect(self) -> Iterator[GaugeMetricFamily]:
        family = GaugeMetricFamily(_GUILD_COUNT_NAME, _GUILD_COUNT_DOC, labels=["guild", "kind"])
        # Runs on the metrics server thread. An exception here would fail the whole
        # /metrics response, so each guild is guarded on its own.
        for guild in list(self._bot.guilds):
            try:
                gid = str(guild.id)
                counts = (
                    ("categories", category_count(guild)),
                    ("channels", len(guild.channels)),
                    ("roles", len(guild.roles)),
                )
            except Exception:
                log.exception("guild count read failed; skipping guild in scrape")
                continue
            for kind, value in counts:
                family.add_metric([gid, kind], value)
        yield family


def category_count(guild: Any) -> int:
    """``len(guild.categories)``, retried once.

    discord.py builds this by iterating the live channel dict, which the event
    loop may resize mid-read (RuntimeError). ``channels``/``roles`` are safe.
    """
    try:
        return len(guild.categories)
    except RuntimeError:
        return len(guild.categories)


def install_guild_count_collector(bot: Any, registry: CollectorRegistry = REGISTRY) -> None:
    """Register the guild gauges once per bot. Idempotent; never raises."""
    if getattr(bot, "_puzzbot_guild_counts", False):
        return
    try:
        registry.register(GuildCountCollector(bot))
    except Exception:
        log.exception("guild count gauges failed to register")
        return
    setattr(bot, "_puzzbot_guild_counts", True)
