"""Root-only load monitoring API over Prometheus.

``/api/root/load`` turns a view (global / guild / hunt), an id and a range into
the whitelisted PromQL in ``load_queries`` and returns plain series JSON.
``/api/root/servers`` lists this bot's servers with their names, active hunts
and Discord structure counts (all from the bot's own cache and DB) plus each
server's peak load from Prometheus.

Every route answers 404 to anyone who is not root, logged out included, so the
API's existence is not revealed. Prometheus being unreachable is a 503 for the
load endpoint; the servers table still answers, with null peaks.
"""
import asyncio
import functools
import logging
import math
import time
from typing import Any

import aiohttp
from quart import Blueprint, abort, jsonify, request

from bot.core.metrics import _category_count
from bot.core.usage import hunt_row_label
from bot.utils import config

from . import data
from . import load_queries
from .auth import current_user, is_root
from .typed_app import bot_app

logger = logging.getLogger(__name__)

load_bp = Blueprint("load", __name__, url_prefix="/api/root")

PROMETHEUS_TIMEOUT_S = 5


class PrometheusUnavailable(Exception):
    """Prometheus could not be reached, timed out, or did not answer success."""


async def _prom_get(path: str, params: dict[str, str]) -> dict[str, Any]:
    """GET a Prometheus HTTP API path; the decoded success body, or raise
    PrometheusUnavailable for any connection error, timeout or non-success."""
    url = config.metrics_prometheus_url.rstrip("/") + path
    try:
        timeout = aiohttp.ClientTimeout(total=PROMETHEUS_TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout) as http:
            async with http.get(url, params=params) as resp:
                if resp.status != 200:
                    raise PrometheusUnavailable(f"HTTP {resp.status}")
                body = await resp.json(content_type=None)
    except PrometheusUnavailable:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
        raise PrometheusUnavailable(str(e)) from e
    if not isinstance(body, dict) or body.get("status") != "success":
        raise PrometheusUnavailable("non-success answer")
    return body


def root_required(view):
    @functools.wraps(view)
    async def wrapper(*args, **kwargs):
        if not is_root(current_user()):
            # Exactly what an unknown /api path gets, so the route's existence
            # isn't advertised.
            abort(404)
        return await view(*args, **kwargs)
    return wrapper


def _number(raw: Any) -> float | None:
    """A Prometheus sample value (a string) as a JSON-safe number, or None."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _result(body: dict[str, Any]) -> list[dict[str, Any]]:
    result = body.get("data", {}).get("result", [])
    return result if isinstance(result, list) else []


async def _panel_json(panel: load_queries.PanelSpec, start: int, end: int, step: int) -> dict[str, Any]:
    params = {
        "query": load_queries.for_step(panel.promql, step),
        "start": str(start),
        "end": str(end),
        "step": str(step),
    }
    body = await _prom_get("/api/v1/query_range", params)
    series = [
        {
            "label": str(s.get("metric", {}).get(panel.label_by, panel.title)),
            "points": [[int(float(ts)), _number(v)] for ts, v in s.get("values", [])],
        }
        for s in _result(body)
    ]
    limit = panel.limit
    if panel.limit_promql is not None:
        limit_body = await _prom_get("/api/v1/query", {"query": panel.limit_promql, "time": str(end)})
        rows = _result(limit_body)
        try:
            limit = _number(rows[0]["value"][1]) if rows else None
        except (KeyError, IndexError, TypeError) as e:
            raise PrometheusUnavailable("malformed limit sample") from e
    return {"key": panel.key, "title": panel.title, "unit": panel.unit,
            "limit": limit, "series": series}


@load_bp.route("/load")
@root_required
async def load():
    view = request.args.get("view", "")
    ident = request.args.get("id")
    rng = load_queries.RANGES.get(request.args.get("range", ""))
    if rng is None:
        return jsonify({"error": "bad_range"}), 400
    try:
        panels = load_queries.panels_for(view, ident, config.metrics_instance)
    except ValueError:
        return jsonify({"error": "bad_view"}), 400
    end = int(time.time())
    start = end - rng.seconds
    # TaskGroup: one failing panel cancels its siblings instead of leaving
    # them querying Prometheus for a response nobody will read.
    unavailable = False
    out: list[dict[str, Any]] = []
    try:
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(_panel_json(p, start, end, rng.step)) for p in panels]
        out = [t.result() for t in tasks]
    except* PrometheusUnavailable:
        logger.warning("Prometheus unavailable for load view %s", view, exc_info=True)
        unavailable = True
    if unavailable:
        return jsonify({"error": "prometheus_unavailable"}), 503
    return jsonify({"panels": list(out)})


async def _active_hunts_by_guild() -> dict[int, list[dict[str, str]]]:
    rows = await data.fetch_all(
        "SELECT hunts.id, hunts.uid, hunts.name, guilds.guild_id AS guild_snowflake "
        "FROM `hunts` JOIN `guilds` ON hunts.guild_id = guilds.id "
        "WHERE hunts.archived = 0 ORDER BY hunts.id ASC"
    )
    by_guild: dict[int, list[dict[str, str]]] = {}
    for row in rows:
        by_guild.setdefault(int(row["guild_snowflake"]), []).append(
            {"uid": hunt_row_label(row), "name": row["name"]})
    return by_guild


async def _peaks(range_key: str) -> dict[str, dict[str, float | None]] | None:
    """{field: {guild id: peak}} for this bot, or None if Prometheus is down."""
    queries = load_queries.server_peak_queries(config.metrics_instance, range_key)
    try:
        bodies = await asyncio.gather(
            *(_prom_get("/api/v1/query", {"query": q}) for q in queries.values()))
    except PrometheusUnavailable:
        logger.warning("Prometheus unavailable for servers peaks", exc_info=True)
        return None
    try:
        return {
            field: {str(r.get("metric", {}).get("guild")): _number(r["value"][1])
                    for r in _result(body)}
            for field, body in zip(queries, bodies)
        }
    except (KeyError, IndexError, TypeError, AttributeError):
        logger.warning("Prometheus returned a malformed servers peaks body", exc_info=True)
        return None


@load_bp.route("/servers")
@root_required
async def servers():
    range_key = request.args.get("range", "")
    if range_key not in load_queries.RANGES:
        return jsonify({"error": "bad_range"}), 400
    hunts, peaks = await asyncio.gather(_active_hunts_by_guild(), _peaks(range_key))
    out = []
    for guild in list(bot_app().bot.guilds):
        gid = str(guild.id)
        out.append({
            "guild_id": gid,
            "name": guild.name,
            "hunts": hunts.get(int(guild.id), []),
            "categories": _category_count(guild),
            "channels": len(guild.channels),
            "roles": len(guild.roles),
            # Prometheus answered but has no series for this guild: no load seen.
            "peak_google_per_min": None if peaks is None else peaks["peak_google_per_min"].get(gid, 0),
            "peak_db_qps": None if peaks is None else peaks["peak_db_qps"].get(gid, 0),
        })
    return jsonify({"servers": out})
