"""Root-only load API (bot/web/load.py) and its PromQL whitelist (load_queries)."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from bot.utils import config
from bot.web import create_app, load_queries

ROOT_ID, OTHER_ID = 111, 5


def _guild(gid, name, categories=2, channels=7, roles=4):
    g = MagicMock()
    g.id = gid
    g.name = name
    g.categories = [object()] * categories
    g.channels = [object()] * channels
    g.roles = [object()] * roles
    return g


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(config, "web_session_secret", "x" * 40)
    monkeypatch.setattr(config, "web_oauth_redirect_uri", "https://dash.test/api/auth/callback")
    monkeypatch.setattr(config, "web_google_oauth_client_id", "")
    monkeypatch.setattr(config, "web_google_oauth_client_secret", "")
    monkeypatch.setattr(config, "web_google_oauth_redirect_uri", "")
    monkeypatch.setattr(config, "web_root_user_ids", frozenset({ROOT_ID}))
    monkeypatch.setattr(config, "metrics_instance", "live")
    monkeypatch.setattr(config, "metrics_prometheus_url", "http://prom.test:9090")
    bot = MagicMock()
    bot.get_cog.return_value = None
    bot.guilds = [_guild(123456789012345678, "Alpha"), _guild(223456789012345678, "Beta", 50, 500, 250)]
    return create_app(bot)


async def _client(app, user_id):
    client = app.test_client()
    if user_id is not None:
        async with client.session_transaction() as sess:
            sess["user"] = {"id": user_id, "username": "u", "global_name": "U", "avatar": None}
    return client


def _matrix(*series):
    """A Prometheus query_range/query answer carrying *series* (metric, values)."""
    return {"status": "success", "data": {"resultType": "matrix", "result": [
        {"metric": metric, "values": values} for metric, values in series]}}


@pytest.fixture
def fake_prometheus():
    """Replace the single Prometheus seam; record every (path, params) asked."""
    calls = []

    async def fake(path, params):
        calls.append((path, params))
        if path == "/api/v1/query":
            return {"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": {}, "value": [1700000000, "151"]}]}}
        return _matrix(({"instance": "live"}, [[1700000000, "12.5"], [1700000015, "NaN"]]),
                       ({"instance": "total"}, [[1700000000, "20"]]))

    with patch("bot.web.load._prom_get", side_effect=fake):
        yield calls


# --- root gate -----------------------------------------------------------------

@pytest.mark.parametrize("path", [
    "/api/root/load?view=global&range=1h",
    "/api/root/servers?range=1h",
])
@pytest.mark.parametrize("user_id", [OTHER_ID, None])
async def test_non_root_and_logged_out_get_404_and_no_prometheus_call(app, fake_prometheus, path, user_id):
    client = await _client(app, user_id)
    resp = await client.get(path)
    # Indistinguishable from an unknown /api path: same status and body.
    unknown = await client.get("/api/root/no-such-route")
    assert unknown.status_code == 404
    assert resp.status_code == unknown.status_code
    assert await resp.get_data() == await unknown.get_data()
    assert fake_prometheus == []


async def test_me_reports_is_root(app):
    root = await (await (await _client(app, ROOT_ID)).get("/api/auth/me")).get_json()
    other = await (await (await _client(app, OTHER_ID)).get("/api/auth/me")).get_json()
    assert root["user"]["is_root"] is True
    assert other["user"]["is_root"] is False


# --- load endpoint ---------------------------------------------------------------

async def test_root_global_returns_panels(app, fake_prometheus):
    client = await _client(app, ROOT_ID)
    resp = await client.get("/api/root/load?view=global&range=1h")
    assert resp.status_code == 200
    data = await resp.get_json()
    keys = [p["key"] for p in data["panels"]]
    assert keys == ["google_per_min", "google_429", "db_connections", "db_qps",
                    "discord_rps", "process_memory", "host_memory", "disk", "db_size", "file_store"]
    google = next(p for p in data["panels"] if p["key"] == "google_per_min")
    assert google["limit"] == 300
    # Series labels come from the instance label; NaN becomes null, strings become floats.
    assert google["series"] == [
        {"label": "live", "points": [[1700000000, 12.5], [1700000015, None]]},
        {"label": "total", "points": [[1700000000, 20.0]]},
    ]
    # db_connections' limit is read from the exporter (instant query), not hard-coded.
    assert next(p for p in data["panels"] if p["key"] == "db_connections")["limit"] == 151
    assert next(p for p in data["panels"] if p["key"] == "discord_rps")["limit"] == 50


async def test_range_maps_to_window_and_step(app, fake_prometheus):
    client = await _client(app, ROOT_ID)
    # Only load.py's clock: patching time.time globally expires the session cookie.
    with patch("bot.web.load.time", SimpleNamespace(time=lambda: 1_700_000_000)):
        resp = await client.get("/api/root/load?view=hunt&id=k3f9qa&range=24h")
    assert resp.status_code == 200
    ranges = [params for path, params in fake_prometheus if path == "/api/v1/query_range"]
    assert ranges and all(p["step"] == "300" for p in ranges)
    assert all(p["start"] == str(1_700_000_000 - 86400) and p["end"] == "1700000000" for p in ranges)
    # The browser never sends PromQL: the query is the whitelisted hunt template.
    assert all('hunt="k3f9qa"' in p["query"] for p in ranges)


@pytest.mark.parametrize("query", [
    "view=nope&range=1h",
    "view=global&range=2h",
    "view=guild&id=1)%20or%20vector(1&range=1h",
    "view=hunt&id=abc%22%7D&range=1h",
    "view=guild&range=1h",
])
async def test_bad_params_are_400_and_never_reach_prometheus(app, fake_prometheus, query):
    client = await _client(app, ROOT_ID)
    resp = await client.get(f"/api/root/load?{query}")
    assert resp.status_code == 400
    assert fake_prometheus == []


# --- Prometheus failure ------------------------------------------------------------

class _FakeResp:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    async def json(self, content_type=None):
        return self._body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeSession:
    """Stands in for aiohttp.ClientSession; get() raises or answers as told."""
    last_timeout = None

    def __init__(self, behaviour, timeout=None):
        self._behaviour = behaviour
        _FakeSession.last_timeout = timeout

    def get(self, url, params=None):
        if isinstance(self._behaviour, BaseException):
            raise self._behaviour
        return self._behaviour

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _session_factory(behaviour):
    return lambda *a, timeout=None, **k: _FakeSession(behaviour, timeout)


@pytest.mark.parametrize("behaviour", [
    aiohttp.ClientConnectionError("refused"),
    asyncio.TimeoutError(),
    _FakeResp(500, {"status": "error"}),
    _FakeResp(200, {"status": "error", "error": "bad query"}),
])
async def test_prometheus_down_is_503(app, behaviour):
    client = await _client(app, ROOT_ID)
    with patch("bot.web.load.aiohttp.ClientSession", _session_factory(behaviour)):
        resp = await client.get("/api/root/load?view=global&range=1h")
    assert resp.status_code == 503
    assert await resp.get_json() == {"error": "prometheus_unavailable"}


async def test_prometheus_timeout_is_five_seconds(app):
    client = await _client(app, ROOT_ID)
    with patch("bot.web.load.aiohttp.ClientSession",
               _session_factory(aiohttp.ClientConnectionError("x"))):
        await client.get("/api/root/load?view=global&range=1h")
    assert _FakeSession.last_timeout is not None
    assert _FakeSession.last_timeout.total == 5


# --- servers endpoint ----------------------------------------------------------------

_HUNT_ROWS = [
    {"id": 7, "uid": "k3f9qa", "name": "Mystery Hunt", "guild_snowflake": 123456789012345678},
    {"id": 9, "uid": "", "name": "Legacy", "guild_snowflake": 123456789012345678},
    {"id": 11, "uid": "zz1", "name": "Elsewhere", "guild_snowflake": 999},
]


async def test_servers_lists_names_hunts_counts_and_peaks(app):
    async def fake(path, params):
        assert path == "/api/v1/query"
        if "google" in params["query"]:
            return {"status": "success", "data": {"result": [
                {"metric": {"guild": "123456789012345678"}, "value": [0, "42"]}]}}
        return {"status": "success", "data": {"result": [
            {"metric": {"guild": "223456789012345678"}, "value": [0, "3.5"]}]}}

    client = await _client(app, ROOT_ID)
    with patch("bot.web.load._prom_get", side_effect=fake), \
         patch("bot.web.load.data.fetch_all", AsyncMock(return_value=_HUNT_ROWS)):
        resp = await client.get("/api/root/servers?range=7d")
    assert resp.status_code == 200
    servers = (await resp.get_json())["servers"]
    assert servers == [
        {"guild_id": "123456789012345678", "name": "Alpha",
         "hunts": [{"uid": "k3f9qa", "name": "Mystery Hunt"}, {"uid": "id:9", "name": "Legacy"}],
         "categories": 2, "channels": 7, "roles": 4,
         "peak_google_per_min": 42.0, "peak_db_qps": 0},
        {"guild_id": "223456789012345678", "name": "Beta", "hunts": [],
         "categories": 50, "channels": 500, "roles": 250,
         "peak_google_per_min": 0, "peak_db_qps": 3.5},
    ]


async def test_servers_peak_queries_cover_range_for_this_instance(app):
    seen = []

    async def fake(path, params):
        seen.append(params["query"])
        return {"status": "success", "data": {"result": []}}

    client = await _client(app, ROOT_ID)
    with patch("bot.web.load._prom_get", side_effect=fake), \
         patch("bot.web.load.data.fetch_all", AsyncMock(return_value=[])):
        await client.get("/api/root/servers?range=30d")
    assert len(seen) == 2
    assert all("[30d:" in q and 'instance="live"' in q for q in seen)


async def test_servers_without_prometheus_still_lists_with_null_peaks(app):
    client = await _client(app, ROOT_ID)
    with patch("bot.web.load.aiohttp.ClientSession",
               _session_factory(aiohttp.ClientConnectionError("down"))), \
         patch("bot.web.load.data.fetch_all", AsyncMock(return_value=_HUNT_ROWS)):
        resp = await client.get("/api/root/servers?range=1h")
    assert resp.status_code == 200
    servers = (await resp.get_json())["servers"]
    assert [s["name"] for s in servers] == ["Alpha", "Beta"]
    assert all(s["peak_google_per_min"] is None and s["peak_db_qps"] is None for s in servers)
    assert servers[1]["channels"] == 500


async def test_servers_bad_range_is_400(app):
    client = await _client(app, ROOT_ID)
    resp = await client.get("/api/root/servers?range=1y")
    assert resp.status_code == 400


# --- whitelist (load_queries) ----------------------------------------------------------

def test_bad_ids_rejected():
    for bad in ['1) or vector(1', 'abc"}', '12', '123456789012345678\n', '']:
        with pytest.raises(ValueError):
            load_queries.panels_for("guild", bad, "live")
    for bad in ['abc"}', 'a' * 17, 'id:', 'id:12x', 'k3f9qa\n', '', None]:
        with pytest.raises(ValueError):
            load_queries.panels_for("hunt", bad, "live")
    with pytest.raises(ValueError):
        load_queries.panels_for("everything", None, "live")


def test_hunt_query_embeds_only_validated_id():
    q = " ".join(p.promql for p in load_queries.panels_for("hunt", "k3f9qa", "live"))
    assert 'hunt="k3f9qa"' in q and 'instance="live"' in q
    q2 = " ".join(p.promql for p in load_queries.panels_for("hunt", "id:42", "test"))
    assert 'hunt="id:42"' in q2 and 'instance="test"' in q2 and 'instance="live"' not in q2


def test_panel_keys_per_view():
    keys = lambda view, ident=None: [p.key for p in load_queries.panels_for(view, ident, "live")]  # noqa: E731
    assert keys("guild", "123456789012345678") == [
        "google_per_min", "db_qps", "discord_rps", "web_rps", "activity"]
    assert keys("hunt", "k3f9qa") == ["google_per_min", "db_qps", "web_rps", "activity"]


def test_guild_queries_filter_guild_and_this_instance():
    for p in load_queries.panels_for("guild", "123456789012345678", "live"):
        assert 'guild="123456789012345678"' in p.promql
        assert 'instance="live"' in p.promql


def test_shared_global_panels_split_by_instance_with_total():
    panels = {p.key: p for p in load_queries.panels_for("global", None, "live")}
    google = panels["google_per_min"]
    # Both bots plus the total, so NOT filtered to this instance.
    assert "sum by (instance)" in google.promql and '"total"' in google.promql
    assert 'instance="live"' not in google.promql
    assert "mysql_global_status_threads_connected" in panels["db_connections"].promql
    assert "puzzbot_db_connections_open" in panels["db_connections"].promql
    assert "node_memory_MemAvailable_bytes" in panels["host_memory"].promql
    disk = panels["disk"]
    assert disk.unit == "bytes" and disk.label_by == "mountpoint"
    assert "node_filesystem_avail_bytes" in disk.promql and "instance" not in disk.promql
    assert disk.limit_promql == 'max(node_filesystem_size_bytes{mountpoint="/"})'
    for key, metric in (("db_size", "puzzbot_db_size_bytes"), ("file_store", "puzzbot_media_bytes")):
        p = panels[key]
        assert p.unit == "bytes" and p.label_by == "instance" and p.limit is None
        assert p.limit_promql is None
        assert f'sum by (instance) ({metric}{{job="puzzbot"}})' in p.promql
        assert '"total"' in p.promql and 'instance="live"' not in p.promql
    assert [p.title for p in (panels["disk"], panels["db_size"], panels["file_store"])] == [
        "Disk space", "Database size", "File store"]
    # Per-bot panels are filtered to this instance.
    for key in ("google_429", "db_qps", "discord_rps", "process_memory"):
        assert 'instance="live"' in panels[key].promql, key


def test_discord_rps_panels_split_by_instance():
    for view, ident in (("global", None), ("guild", "123456789012345678")):
        p = next(p for p in load_queries.panels_for(view, ident, "live") if p.key == "discord_rps")
        assert p.promql.startswith("sum by (instance)"), view
        assert p.label_by == "instance", view


def test_instance_value_is_escaped():
    p = load_queries.panels_for("global", None, 'li"ve')[1]
    assert 'instance="li\\"ve"' in p.promql


@pytest.mark.parametrize("rng,step", [("1h", 15), ("6h", 60), ("24h", 300), ("7d", 1800), ("30d", 7200)])
def test_ranges(rng, step):
    assert load_queries.RANGES[rng].step == step


def test_long_steps_keep_peaks():
    """A 2 h step must not sample one 1-minute rate per 2 h: wrap as a peak subquery."""
    expr = 'sum(rate(puzzbot_db_queries_total{instance="live"}[1m]))'
    assert load_queries.for_step(expr, 15) == expr
    assert load_queries.for_step(expr, 7200) == f"max_over_time(({expr})[7200s:1m])"


def test_root_check():
    from bot.web.auth import is_root
    with patch("bot.web.auth.config", SimpleNamespace(web_root_user_ids=frozenset({ROOT_ID}))):
        assert is_root({"id": ROOT_ID}) is True
        assert is_root({"id": str(ROOT_ID)}) is True
        assert is_root({"id": OTHER_ID}) is False
        assert is_root(None) is False


# --- malformed Prometheus bodies ---------------------------------------------------

async def test_load_malformed_limit_sample_is_503(app):
    async def fake(path, params):
        if path == "/api/v1/query":
            return {"status": "success", "data": {"result": [{"metric": {}, "value": []}]}}
        return _matrix(({"instance": "live"}, [[1700000000, "1"]]))

    with patch("bot.web.load._prom_get", side_effect=fake):
        resp = await (await _client(app, ROOT_ID)).get("/api/root/load?view=global&range=1h")
    assert resp.status_code == 503


async def test_servers_malformed_peak_sample_gives_null_peaks(app):
    async def fake(path, params):
        return {"status": "success", "data": {"result": [{"metric": {"guild": "1"}, "value": []}]}}

    with patch("bot.web.load._prom_get", side_effect=fake):
        resp = await (await _client(app, ROOT_ID)).get("/api/root/servers?range=1h")
    assert resp.status_code == 200
    for server in (await resp.get_json())["servers"]:
        assert server["peak_google_per_min"] is None and server["peak_db_qps"] is None
