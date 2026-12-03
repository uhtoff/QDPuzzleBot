"""Whitelisted PromQL for the root load dashboard.

The browser never sends PromQL: it picks a view, an id and a range, and this
module maps them onto fixed templates. Ids are validated against strict
patterns before they are embedded, and every embedded value is escaped as a
PromQL string literal, so nothing the browser sends can change a query's shape.

Shared resources (the Google quota, MariaDB connections, host memory) show each
bot ``instance`` plus a total; everything else is filtered to this bot's own
``instance`` (``metrics.instance`` in config).
"""
import re
from dataclasses import dataclass

GUILD_ID_RE = re.compile(r"\d{15,21}")
HUNT_ID_RE = re.compile(r"[A-Za-z0-9]{1,16}|id:\d+")

GOOGLE_LIMIT_PER_MIN = 300
DISCORD_LIMIT_PER_S = 50


@dataclass(frozen=True)
class Range:
    seconds: int
    step: int  # seconds between points


RANGES: dict[str, Range] = {
    "1h": Range(3600, 15),
    "6h": Range(6 * 3600, 60),
    "24h": Range(24 * 3600, 5 * 60),
    "7d": Range(7 * 86400, 30 * 60),
    "30d": Range(30 * 86400, 2 * 3600),
}


@dataclass(frozen=True)
class PanelSpec:
    key: str
    title: str
    unit: str
    promql: str
    # Series label: the value of this label on each result series.
    label_by: str
    # A fixed limit line, or a PromQL instant query that yields one, or neither.
    limit: float | None = None
    limit_promql: str | None = None


def _q(value: str) -> str:
    """*value* as a double-quoted PromQL string literal."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def for_step(expr: str, step: int) -> str:
    """The query to run at *step* seconds per point.

    Panels are 1-minute rates or instant gauges. Up to a 1-minute step that is
    what each point shows; beyond it, sampling one value per step would miss the
    spikes the limit lines are there for, so each point becomes the peak of the
    expression over its step, evaluated every minute.
    """
    if step <= 60:
        return expr
    return f"max_over_time(({expr})[{step}s:1m])"


def _with_total(per_instance: str, total: str, total_label: str) -> str:
    """Per-instance series plus a total series, all labelled by ``instance``."""
    return (f'{per_instance} or label_replace({total}, "instance", {_q(total_label)}, "", "")')


def _global(instance: str) -> list[PanelSpec]:
    me = f"instance={_q(instance)}"
    google = "rate(puzzbot_google_requests_total[1m])"
    return [
        PanelSpec(
            "google_per_min", "Google API calls (all bots)", "calls/min",
            _with_total(f"sum by (instance) ({google}) * 60", f"sum({google}) * 60", "total"),
            "instance", limit=GOOGLE_LIMIT_PER_MIN),
        PanelSpec(
            "google_429", "Google 429 responses", "responses/min",
            f'sum by (api) (rate(puzzbot_google_requests_total{{{me},outcome="429"}}[1m])) * 60',
            "api"),
        PanelSpec(
            "db_connections", "MariaDB connections", "connections",
            _with_total('sum by (instance) (puzzbot_db_connections_open{job="puzzbot"})',
                        "sum(mysql_global_status_threads_connected)", "MariaDB total"),
            "instance", limit_promql="max(mysql_global_variables_max_connections)"),
        PanelSpec(
            "db_qps", "Database queries", "queries/s",
            f"sum by (instance) (rate(puzzbot_db_queries_total{{{me}}}[1m]))", "instance"),
        PanelSpec(
            "discord_rps", "Discord REST requests", "requests/s",
            f"sum by (instance) (rate(puzzbot_discord_requests_total{{{me}}}[1m]))",
            "instance", limit=DISCORD_LIMIT_PER_S),
        PanelSpec(
            "process_memory", "Bot memory", "bytes",
            f'sum by (instance) (process_resident_memory_bytes{{job="puzzbot",{me}}})',
            "instance"),
        PanelSpec(
            "host_memory", "Host memory", "bytes",
            _with_total('sum by (instance) (process_resident_memory_bytes{job="puzzbot"})',
                        "sum(node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes)",
                        "host used"),
            "instance", limit_promql="max(node_memory_MemTotal_bytes)"),
        PanelSpec(
            "disk", "Disk space", "bytes",
            'sum by (mountpoint) (node_filesystem_size_bytes{fstype=~"ext4|xfs|btrfs"}'
            ' - node_filesystem_avail_bytes{fstype=~"ext4|xfs|btrfs"})',
            "mountpoint", limit_promql='max(node_filesystem_size_bytes{mountpoint="/"})'),
        PanelSpec(
            "db_size", "Database size", "bytes",
            _with_total('sum by (instance) (puzzbot_db_size_bytes{job="puzzbot"})',
                        'sum(puzzbot_db_size_bytes{job="puzzbot"})', "total"),
            "instance"),
        PanelSpec(
            "file_store", "File store", "bytes",
            _with_total('sum by (instance) (puzzbot_media_bytes{job="puzzbot"})',
                        'sum(puzzbot_media_bytes{job="puzzbot"})', "total"),
            "instance"),
    ]


def _scoped(selector: str, with_discord: bool) -> list[PanelSpec]:
    """Guild or hunt panels; *selector* is the already-escaped label matcher list."""
    panels = [
        PanelSpec(
            "google_per_min", "Google API calls", "calls/min",
            f"sum by (api) (rate(puzzbot_google_requests_total{{{selector}}}[1m])) * 60",
            "api", limit=GOOGLE_LIMIT_PER_MIN),
        PanelSpec(
            "db_qps", "Database queries", "queries/s",
            f"sum by (instance) (rate(puzzbot_db_queries_total{{{selector}}}[1m]))", "instance"),
    ]
    if with_discord:
        panels.append(PanelSpec(
            "discord_rps", "Discord REST requests", "requests/s",
            f"sum by (instance) (rate(puzzbot_discord_requests_total{{{selector}}}[1m]))",
            "instance", limit=DISCORD_LIMIT_PER_S))
    panels += [
        PanelSpec(
            "web_rps", "Dashboard requests", "requests/s",
            f"sum by (instance) (rate(puzzbot_web_requests_total{{{selector}}}[1m]))", "instance"),
        PanelSpec(
            "activity", "Hunt activity", "events/min",
            f"sum by (kind) (rate(puzzbot_activity_events_total{{{selector}}}[1m])) * 60", "kind"),
    ]
    return panels


def panels_for(view: str, ident: str | None, instance: str) -> list[PanelSpec]:
    """The panels for *view*; ValueError on an unknown view or an invalid id."""
    me = f"instance={_q(instance)}"
    if view == "global":
        return _global(instance)
    if view == "guild":
        if not isinstance(ident, str) or not GUILD_ID_RE.fullmatch(ident):
            raise ValueError("invalid guild id")
        return _scoped(f"{me},guild={_q(ident)}", with_discord=True)
    if view == "hunt":
        if not isinstance(ident, str) or not HUNT_ID_RE.fullmatch(ident):
            raise ValueError("invalid hunt id")
        return _scoped(f"{me},hunt={_q(ident)}", with_discord=False)
    raise ValueError("unknown view")


def server_peak_queries(instance: str, range_key: str) -> dict[str, str]:
    """Instant queries for each guild's peak Google calls/min and DB queries/s
    over *range_key*, keyed by the servers-table field they fill."""
    window = range_key  # already validated against RANGES by the caller
    me = f"instance={_q(instance)}"
    return {
        "peak_google_per_min": (
            f"max_over_time((sum by (guild) (rate(puzzbot_google_requests_total{{{me}}}[1m])) * 60)"
            f"[{window}:1m])"),
        "peak_db_qps": (
            f"max_over_time((sum by (guild) (rate(puzzbot_db_queries_total{{{me}}}[1m])))"
            f"[{window}:1m])"),
    }
