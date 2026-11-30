# Load Monitoring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Count the bot's Google, DB, Discord and web load per hunt and per server, store it in Prometheus on the Plesk box, and show it on a root-only Load page in the dashboard.

**Architecture:** A `contextvars` usage context carries `(guild, hunt)` labels from each entry point (bang command, web route, background loop) down to four chokepoints that increment `prometheus_client` metrics in memory. The bot serves them on a localhost port; Prometheus (plus `mysqld_exporter`, `node_exporter`) scrapes both bots. A root-only API maps a fixed set of views to whitelisted PromQL and returns series to a new SPA page.

**Tech Stack:** Python 3.12, discord.py 2.7.1, Quart, mysql-connector, google-api-python-client, `prometheus_client` (new), aiohttp (existing) for Prometheus HTTP API; React/Mantine/Vite/vitest frontend; Prometheus + exporters as systemd services on AlmaLinux.

**Spec:** `docs/superpowers/specs/2026-11-30-load-monitoring-design.md`

## Global Constraints

- Metric labels are ids only: `guild` = Discord snowflake as a string, `hunt` = hunt uid, or `id:<row id>` when the uid is empty; unset = `"none"`. Never names, answers, channel names, message content or user ids.
- Counting is in-memory only — no DB write per counted event.
- Metrics failures never stop the bot: bind failure logs a warning and continues.
- Config keys (all optional, `config.json.dist` updated): `metrics.enabled` (default false), `metrics.port` (default 9101), `metrics.instance` (default `"dev"`), `metrics.prometheus_url` (default `"http://127.0.0.1:9090"`), `web.root_user_ids` (list of Discord user id strings, default `[]`).
- Metrics HTTP server binds `127.0.0.1` only. Bind retries for up to 60 s.
- Browser never sends PromQL; the server picks from a fixed whitelist.
- Root data API returns **404** (not 403) for non-root users.
- Prometheus: scrape 15 s, retention 90 d, all listeners on 127.0.0.1.
- Limits shown: Google 300/min (both bots summed), MariaDB `max_connections` (read from exporter), Discord 50 req/s per bot, per guild 50 categories / 500 channels / 250 roles.
- Each dashboard resolves only its own bot's guild/hunt names; shared graphs (Google, MariaDB, host) show each `instance` plus the total.
- Python tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/lm-test.log 2>&1`. Before push: `pipenv run ruff check` and `pipenv run basedpyright bot/` (0 errors).
- Frontend: `cd frontend && npx vitest run <file>`; `npm run build` must pass (tsc).

## Review Focus

1. **Context leakage into long-lived tasks** — a task created while a command's context is set inherits its labels forever. Loops started from `setup_hook`/cog load must record `"none"` unless they set labels per iteration. (Test in Task 1 + Task 6.)
2. **Bogus ids must not mint series** — a web request for a non-existent hunt uid must not create a `hunt` label value; labels are set only after successful resolution. (Test in Task 5.)
3. **Cursor proxy must be transparent** — `lastrowid`, `rowcount`, `fetchone/fetchall`, `close`, iteration behave exactly as before, and an `execute` that raises still raises (and is still counted). (Test in Task 3.)
4. **Prometheus down or slow** — the Load API answers 503 `{"error": "prometheus_unavailable"}` within ~5 s; the rest of the dashboard is unaffected. (Test in Task 8.)
5. **Old process still holds the metrics port after a push restart** — the new bot starts normally and binds once the port frees, within 60 s. (Test in Task 2.)

---

### Task 1: Usage context and config

**Files:**
- Create: `bot/core/usage.py`
- Modify: `bot/utils/config.py` (metrics + root keys), `config.json.dist`
- Test: `tests/test_usage_context.py`

**Interfaces:**
- Produces:
  - `hunt_label(hunt) -> str` — `hunt.uid` if truthy else `f"id:{hunt.id}"`; `None` → `"none"`.
  - `set_current(guild=None, hunt=None) -> None` — sets the labels for the rest of the current task/context. `guild` is an int/str snowflake or a discord Guild; `hunt` is a HuntData or a label string.
  - `usage_context(guild=None, hunt=None)` — context manager that sets then restores.
  - `current_labels() -> tuple[str, str]` — `(guild, hunt)`, each `"none"` when unset.
  - config attributes: `config.metrics_enabled: bool`, `config.metrics_port: int`, `config.metrics_instance: str`, `config.metrics_prometheus_url: str`, `config.web_root_user_ids: frozenset[int]`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_labels_default_none():
    assert usage.current_labels() == ("none", "none")

async def test_labels_cross_to_thread():
    with usage.usage_context(guild=123, hunt="k3f9qa"):
        assert await asyncio.to_thread(usage.current_labels) == ("123", "k3f9qa")
    assert usage.current_labels() == ("none", "none")

async def test_context_restored_after_block_so_later_tasks_are_unlabelled():
    with usage.usage_context(guild=1, hunt="a"):
        pass
    async def labels(): return usage.current_labels()
    assert await asyncio.create_task(labels()) == ("none", "none")

def test_hunt_label_falls_back_to_row_id():
    assert usage.hunt_label(SimpleNamespace(uid="", id=42)) == "id:42"
    assert usage.hunt_label(SimpleNamespace(uid="abc123", id=42)) == "abc123"
    assert usage.hunt_label(None) == "none"

def test_guild_accepts_guild_object():
    with usage.usage_context(guild=SimpleNamespace(id=99)):
        assert usage.current_labels()[0] == "99"

def test_root_user_ids_parsed_as_ints():  # build Config from a dict with web.root_user_ids ["111", "222"]
    assert cfg.web_root_user_ids == frozenset({111, 222})
```

- [ ] **Step 2: Run** — `timeout 180 pipenv run python -m pytest tests/test_usage_context.py -q > /tmp/lm-test.log 2>&1`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `bot/core/usage.py` with one module-level `ContextVar[tuple[str, str]]` default `("none", "none")`; add the config keys (mirror how `web` keys are read in `bot/utils/config.py`) and the `metrics` block to `config.json.dist`.
- [ ] **Step 4: Run** — same command. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(metrics): usage context labels and metrics config"`

### Task 2: Metric definitions and the metrics server

**Files:**
- Modify: `Pipfile` / `Pipfile.lock` (`prometheus_client`, pin exact current version)
- Create: `bot/core/metrics.py`
- Modify: `bot/__init__.py` (`setup_hook`, next to `start_web`)
- Test: `tests/test_metrics_server.py`

**Interfaces:**
- Consumes: `usage.current_labels()`, `config.metrics_*`.
- Produces (module `bot.core.metrics`), all on the default registry:
  - `GOOGLE_REQUESTS = Counter("puzzbot_google_requests_total", …, ["guild", "hunt", "api", "outcome"])`
  - `GOOGLE_RETRY_SECONDS = Counter("puzzbot_google_retry_seconds_total", …, ["guild", "hunt"])`
  - `DB_QUERIES = Counter("puzzbot_db_queries_total", …, ["guild", "hunt"])`
  - `DB_QUERY_SECONDS = Histogram("puzzbot_db_query_seconds", …)` (no labels)
  - `DB_CONNECTIONS = Gauge("puzzbot_db_connections_open", …)`
  - `DISCORD_REQUESTS = Counter("puzzbot_discord_requests_total", …, ["guild", "outcome"])`
  - `WEB_REQUESTS = Counter("puzzbot_web_requests_total", …, ["guild", "hunt", "route", "status"])`
  - `WEB_REQUEST_SECONDS = Histogram("puzzbot_web_request_seconds", …, ["route"])`
  - `ACTIVITY_EVENTS = Counter("puzzbot_activity_events_total", …, ["guild", "hunt", "kind"])`
  - `labels() -> dict[str, str]` → `{"guild": …, "hunt": …}` from the usage context.
  - `async start_metrics_server(port: int, *, retry_for: float = 60.0, interval: float = 2.0) -> bool` — tries `prometheus_client.start_http_server(port, addr="127.0.0.1")` (in a thread) until success or `retry_for` elapses; logs a warning on final failure; never raises.

- [ ] **Step 1: Write the failing tests**

```python
async def test_server_binds_and_serves(unused_tcp_port):
    assert await metrics.start_metrics_server(unused_tcp_port, retry_for=0)
    body = urllib.request.urlopen(f"http://127.0.0.1:{unused_tcp_port}/metrics").read().decode()
    assert "puzzbot_db_queries_total" in body

async def test_busy_port_retries_then_binds(unused_tcp_port):
    blocker = socket.socket(); blocker.bind(("127.0.0.1", unused_tcp_port)); blocker.listen()
    asyncio.get_running_loop().call_later(0.3, blocker.close)
    assert await metrics.start_metrics_server(unused_tcp_port, retry_for=3, interval=0.1)

async def test_busy_port_gives_up_without_raising(unused_tcp_port, caplog):
    blocker = socket.socket(); blocker.bind(("127.0.0.1", unused_tcp_port)); blocker.listen()
    assert await metrics.start_metrics_server(unused_tcp_port, retry_for=0.3, interval=0.1) is False
    assert "metrics" in caplog.text.lower()
```

(If `unused_tcp_port` is not available from installed plugins, bind a socket to port 0 to pick one.)

- [ ] **Step 2: Run** — FAIL (module missing).
- [ ] **Step 3: Implement** `bot/core/metrics.py`; in `setup_hook`, when `config.metrics_enabled`, schedule `start_metrics_server(config.metrics_port)` as a background task (do not await the retry loop on the startup path). The guild-count collector is added in Task 7.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(metrics): metric definitions and localhost metrics server`

### Task 3: Count Google and DB calls

**Files:**
- Modify: `bot/utils/gsheets.py` (`_execute`, `execute_sync`, `execute_with_retry`)
- Modify: `bot/store/__init__.py` (`MySQLReconnector.cursor`, `dict_cursor`, `_connect`, `close`, the reconnect path in `_ensure`)
- Test: `tests/test_metrics_google_db.py`

**Interfaces:**
- Consumes: `metrics.GOOGLE_REQUESTS`, `GOOGLE_RETRY_SECONDS`, `DB_QUERIES`, `DB_QUERY_SECONDS`, `DB_CONNECTIONS`, `metrics.labels()`.
- Produces: `gsheets._api_of(request) -> str` (`"sheets"` when `request.uri` host is `sheets.googleapis.com`, `"drive"` for `www.googleapis.com/drive` or `drive.googleapis.com`, else `"other"`); `gsheets._outcome_of(error | None) -> str` (`"ok"`, `"429"`, `"5xx"`, `"error"`).

- [ ] **Step 1: Write the failing tests** (read counter values with `REGISTRY.get_sample_value`):

```python
async def test_google_call_counted_with_labels(fake_request_ok):   # fake request: uri on sheets host, execute() returns {}
    before = sample("puzzbot_google_requests_total", guild="5", hunt="h1", api="sheets", outcome="ok")
    with usage.usage_context(guild=5, hunt="h1"):
        await gsheets.execute_with_retry(fake_request_ok)
    assert sample(...same labels...) == before + 1

async def test_429_then_ok_counts_both_and_retry_seconds(monkeypatch):  # first execute raises HttpError(resp.status=429, retry-after 0.01)
    # assert outcome="429" +1, outcome="ok" +1, puzzbot_google_retry_seconds_total increased by ~0.01 (> 0)

def test_drive_uri_classified():
    assert gsheets._api_of(SimpleNamespace(uri="https://www.googleapis.com/drive/v3/files")) == "drive"

def test_db_execute_counted_and_cursor_transparent(fake_conn):  # MySQLReconnector with _connect patched to return a fake connection
    with usage.usage_context(guild=7, hunt="h2"):
        cur = db.cursor(); cur.execute("INSERT ...", ()); 
    assert cur.lastrowid == fake_conn.cursor_obj.lastrowid
    assert cur.rowcount == fake_conn.cursor_obj.rowcount
    assert sample("puzzbot_db_queries_total", guild="7", hunt="h2") == before + 1

def test_db_execute_error_still_raises_and_counts(fake_conn_raising):
    with pytest.raises(mysql.connector.Error): db.dict_cursor().execute("SELECT 1")
    # counted +1

def test_connection_gauge_tracks_open_and_close(fake_conn):
    # _ensure() opens -> gauge +1; close() -> gauge -1; a reconnect (ping fails) leaves it unchanged net
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** In `_execute`, time nothing; increment `GOOGLE_REQUESTS` once per attempt with the outcome. Add the backoff `delay` to `GOOGLE_RETRY_SECONDS` in both retry loops. For DB, return a thin proxy class `_CountingCursor` (in `bot/store/__init__.py`) whose `execute`/`executemany` increment `DB_QUERIES` and observe `DB_QUERY_SECONDS`, and whose `__getattr__` forwards everything else; keep `dict_cursor`'s `DictCursor` type via `cast`. Gauge: `inc()` in `_connect`, `dec()` wherever a connection is closed.
- [ ] **Step 4: Run** — PASS; also run `tests/test_activity_slots_live_db.py tests/test_bridge_conn_serialisation.py` to confirm the proxy breaks nothing.
- [ ] **Step 5: Commit** — `feat(metrics): count Google API calls and DB queries/connections`

### Task 4: Count Discord HTTP requests

**Files:**
- Modify: `bot/core/metrics.py` (add `install_discord_counter(http_client) -> None`)
- Modify: `bot/__init__.py` (`setup_hook` calls it with `bot.http`)
- Test: `tests/test_metrics_discord.py`

**Interfaces:**
- Produces: `install_discord_counter(http)` wraps the instance's `request` coroutine: increments `DISCORD_REQUESTS{guild, outcome}` where `guild` is `str(route.guild_id)` if present, else the usage-context guild; `outcome` = `"ok"`, or `str(exc.status)` for `discord.HTTPException`, or `"error"`. Re-raises unchanged. Also attaches a `logging.Filter` to logger `discord.http` that increments `DISCORD_REQUESTS{outcome="429"}` for discord.py's internally retried rate-limit records.

- [ ] **Step 1: Write the failing tests**

```python
async def test_request_counted_by_route_guild():
    http = SimpleNamespace(request=AsyncMock(return_value={}))
    metrics.install_discord_counter(http)
    await http.request(discord.http.Route("GET", "/guilds/{guild_id}/roles", guild_id=55))
    # puzzbot_discord_requests_total{guild="55",outcome="ok"} +1

async def test_http_exception_reraised_and_counted():
    # request raises discord.HTTPException(response with status 403, "x") -> re-raised; outcome="403" +1

def test_rate_limit_log_record_counted():
    # Build the record text from discord/http.py's actual 429 warning format (read it in discord 2.7.1
    # and copy the literal); log it on logger "discord.http" at its real level; outcome="429" +1.
    # Add a second assertion that the literal still appears in inspect.getsource(discord.http) so a
    # discord.py upgrade that rewords it fails this test loudly.
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(metrics): count Discord REST requests and rate limits`

### Task 5: Web request metrics and route attribution

**Files:**
- Modify: `bot/web/__init__.py` (`create_app`: `before_request` timer, `after_request` counter)
- Modify: `bot/web/api.py` (`_load_visible_hunt`), `bot/web/actions.py` (`_resolve_visible_hunt`, `require_organiser`)
- Test: `tests/test_metrics_web.py`

**Interfaces:**
- Consumes: `usage.set_current`, `usage.hunt_label`, `metrics.WEB_REQUESTS`, `WEB_REQUEST_SECONDS`.
- Produces: `route` label = `request.url_rule.rule` or `"unmatched"`; labels read in `after_request` from the usage context the handler set.

- [ ] **Step 1: Write the failing tests** (use the existing Quart test-client fixtures from other web tests, e.g. `tests/test_admin_route_refusals.py`):

```python
async def test_hunt_route_counted_with_hunt_label(client_logged_in_with_visible_hunt):
    await client.get(f"/api/hunts/{uid}")       # an existing GET that calls _load_visible_hunt
    # puzzbot_web_requests_total{guild=<snowflake>, hunt=uid, route="/api/hunts/<uid>", status="200"} +1

async def test_unknown_hunt_uid_mints_no_series(client_logged_in):
    await client.get("/api/hunts/zzzzzz")
    assert 'hunt="zzzzzz"' not in generate_latest().decode()

async def test_unmatched_path_uses_fixed_route_label(client):
    await client.get("/api/does-not-exist-123")
    assert "does-not-exist-123" not in generate_latest().decode()
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** — call `usage.set_current(guild=…, hunt=…)` only after the hunt/guild resolves and visibility passes; `require_organiser` sets `guild` only. **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(metrics): web request metrics with hunt/guild attribution`

### Task 6: Bang-command and background attribution, activity events

**Files:**
- Modify: `bot/__init__.py` (a bot-wide `before_invoke` that sets `guild` from `ctx.guild`)
- Modify: `bot/cogs/puzzles.py` (`cog_before_invoke`: set hunt once resolved)
- Modify: `bot/cogs/sheet_activity.py` (per hunt iteration), `bot/cogs/voice.py` (per hunt in the sweep), `bot/cogs/activity.py` (`on_message`: guild + puzzle's hunt if cheaply known, else guild only), the `@tasks.loop` in `bot/cogs/puzzles.py`
- Modify: `bot/store/mysqldb.py` (`add_chat` → `ACTIVITY_EVENTS{kind="chat"}`, `mark_sheet_edited` → `{kind="sheet_edit"}`)
- Test: `tests/test_metrics_attribution.py`

**Interfaces:**
- Consumes: `usage.set_current`, `usage.usage_context`, `usage.hunt_label`, `metrics.ACTIVITY_EVENTS`.

- [ ] **Step 1: Write the failing tests** — one sample per kind of entry point:

```python
async def test_cog_before_invoke_sets_hunt(make_cog ...):   # use the existing make_cog()/ctx helpers
    await cog.cog_before_invoke(ctx_in_puzzle_channel)
    assert usage.current_labels() == (str(guild.id), hunt.uid)

async def test_sheet_activity_iteration_labels_each_hunt(monkeypatch):
    # two hunts in files_hunt_folders; the patched Drive list call records current_labels();
    # assert it saw ("none"? no: the guild of hunt 1, "uid1") then (guild 2, "uid2") — order matters, so two hunts

async def test_loop_started_at_setup_is_unlabelled():
    # after a labelled command context, a loop iteration that has not set labels records ("none","none")

def test_add_chat_counts_activity_event(live_db or fake):
    # with usage_context(guild=1, hunt="h"): ActivitySlotDb.add_chat(...) -> kind="chat" +1
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement** — every loop sets labels at the start of each per-hunt iteration with `usage_context`, so nothing leaks to the next hunt. **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(metrics): attribute bang commands and background loops to hunts`

### Task 7: Discord structure gauges (scrape-time collector)

**Files:**
- Modify: `bot/core/metrics.py` (add `GuildCountCollector`, registered in `setup_hook` with the bot)
- Test: `tests/test_metrics_guild_counts.py`

**Interfaces:**
- Produces: gauge family `puzzbot_discord_guild_count{guild, kind}` with `kind` ∈ `categories`, `channels`, `roles`; computed from `bot.guilds` on each scrape (cache only, no API calls). `channels` counts every guild channel including categories (Discord's 500 cap counts categories).

- [ ] **Step 1: Test** — fake bot with two guilds of different counts; `collect()` yields both with correct values (two guilds so a swap is caught).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(metrics): per-server Discord category/channel/role gauges`

### Task 8: Root-only Load API

**Files:**
- Create: `bot/web/load.py` (blueprint `load_bp`, registered in `create_app`), `bot/web/load_queries.py` (whitelist)
- Modify: `bot/web/auth.py` (`is_root(user) -> bool`; `/me` payload gains `"is_root"`)
- Test: `tests/test_load_api.py`

**Interfaces:**
- Consumes: `config.web_root_user_ids`, `config.metrics_prometheus_url`, `config.metrics_instance`.
- Produces:
  - `GET /api/root/load?view=global|guild|hunt&id=<id>&range=1h|6h|24h|7d|30d` → `{"panels": [{"key": str, "title": str, "unit": str, "limit": number|null, "series": [{"label": str, "points": [[unix_s, value], …]}]}]}`
  - `GET /api/root/servers?range=…` → `{"servers": [{"guild_id": str, "name": str, "hunts": [{"uid": str, "name": str}], "categories": int, "channels": int, "roles": int, "peak_google_per_min": number, "peak_db_qps": number}]}` (names from the bot's own cache/DB at request time)
  - `load_queries.panels_for(view: str, ident: str | None, instance: str) -> list[PanelSpec]`; raises `ValueError` on unknown view or invalid id. `guild` id must match `^\d{15,21}$`; hunt id must match `^[A-Za-z0-9]{1,16}$|^id:\d+$`.
  - Steps: 1h→15s, 6h→60s, 24h→5m, 7d→30m, 30d→2h. Prometheus timeout 5 s.
- Panels (exact keys): global → `google_per_min` (by instance + total, limit 300), `google_429`, `db_connections` (this bot, MariaDB `mysql_global_status_threads_connected` total, limit = `mysql_global_variables_max_connections`), `db_qps`, `discord_rps` (limit 50), `process_memory`, `host_memory`; guild → `google_per_min`, `db_qps`, `discord_rps`, `web_rps`, `activity`; hunt → same as guild minus `discord_rps`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_non_root_gets_404(client_logged_in_as(user_id=5)):          # root_user_ids = {111}
    assert (await client.get("/api/root/load?view=global&range=1h")).status_code == 404

async def test_root_global_returns_panels(client_logged_in_as(111), fake_prometheus):  # patch the aiohttp call
    data = await (await client.get("/api/root/load?view=global&range=1h")).get_json()
    assert [p["key"] for p in data["panels"]][:2] == ["google_per_min", "google_429"]
    assert next(p for p in data["panels"] if p["key"] == "google_per_min")["limit"] == 300

def test_bad_ids_rejected():
    for bad in ['1) or vector(1', 'abc"}', '12']:
        with pytest.raises(ValueError): load_queries.panels_for("guild", bad, "live")

def test_hunt_query_embeds_only_validated_id():
    q = " ".join(p.promql for p in load_queries.panels_for("hunt", "k3f9qa", "live"))
    assert 'hunt="k3f9qa"' in q and 'instance="live"' in q

async def test_prometheus_down_is_503(client_logged_in_as(111), prometheus_unreachable):
    r = await client.get("/api/root/load?view=global&range=1h")
    assert r.status_code == 503 and (await r.get_json()) == {"error": "prometheus_unavailable"}

async def test_me_reports_is_root(client_logged_in_as(111)):  # and False for 5
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** Prometheus `instance` label is set by the scrape config (Task 10) to the same strings as `metrics.instance`. **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** — `feat(dashboard): root-only load API over Prometheus`

### Task 9: Load page in the SPA

**Files:**
- Create: `frontend/src/pages/Load.tsx`, `frontend/src/components/LoadChart.tsx`, `frontend/src/lib/loadChart.ts` (+ `loadChart.test.ts`)
- Modify: `frontend/src/App.tsx` (route `/root/load`), `frontend/src/components/AppShellLayout.tsx` (menu item "Load" only when `me.is_root`), `frontend/src/api.ts` + `frontend/src/types.ts` (calls/types matching Task 8)

**Interfaces:**
- Consumes: Task 8 JSON shapes; `/me` `is_root`.
- Produces: `loadChart.toPath(points, width, height, yMax) -> string` (SVG path), `loadChart.yMaxFor(series, limit) -> number` (max of data and limit, ×1.1 headroom).

- [ ] **Step 1: Tests** (`loadChart.test.ts`): `yMaxFor` with a limit above the data returns `limit*1.1`; with data above the limit returns `dataMax*1.1`; `toPath` on two points with different times maps the earlier one left of the later (order check); empty series → `""`.
- [ ] **Step 2: Run** `cd frontend && npx vitest run src/lib/loadChart.test.ts` — FAIL.
- [ ] **Step 3: Implement.** Page layout: range picker (1h/6h/24h/7d/30d); Global panels; Servers table (name, hunts, categories n/50, channels n/500, roles n/250, peak Google/min, peak DB q/s) → click goes to `?view=guild&id=…`; guild view lists its hunts → `?view=hunt&id=…`. Limit drawn as a dashed horizontal line labelled with its value. A 503 shows "Prometheus is not reachable" in place of the panels. Hand-rolled SVG — no new chart dependency.
- [ ] **Step 4: Run** the vitest file and `cd frontend && npm run build` — PASS.
- [ ] **Step 5: Commit** — `feat(dashboard): root Load page`

### Task 10: Prometheus on the Plesk box (ops files + hand-over)

**Files:**
- Create: `ops/monitoring/prometheus.yml`, `ops/monitoring/prometheus.service`, `ops/monitoring/mysqld_exporter.service`, `ops/monitoring/node_exporter.service`, `ops/monitoring/mysqld_exporter.sql`, `ops/monitoring/INSTALL.md`

**Content pinned:**
- `prometheus.yml`: `scrape_interval: 15s`; jobs `puzzbot` with two static targets `127.0.0.1:<live port>` labelled `instance: live` and `127.0.0.1:<test port>` labelled `instance: test` (use `relabel_configs` or per-target `labels`, so `instance` is the plain string); `mysqld` → `127.0.0.1:9104`; `node` → `127.0.0.1:9100`.
- Services: Prometheus `--web.listen-address=127.0.0.1:9090 --storage.tsdb.retention.time=90d`; exporters bound to 127.0.0.1; each runs as its own system user.
- SQL: `CREATE USER 'exporter'@'localhost' IDENTIFIED BY '<set by Russ>' WITH MAX_USER_CONNECTIONS 3; GRANT PROCESS, REPLICATION CLIENT, SELECT ON performance_schema.* TO …` (no grants on puzzbot schemas). Use MariaDB-valid syntax; note `REPLICATION CLIENT` is `BINLOG MONITOR` on MariaDB ≥10.5 — grant whichever the server accepts.
- `INSTALL.md`: pre-checks (free ports 9090/9100/9104, whether Plesk's Monitoring/Grafana extension already uses them; free RAM); one root block: download pinned release tarballs (exact versions + sha256 from the upstream release pages), create users/dirs, install units, `promtool check config /etc/prometheus/prometheus.yml && systemctl enable --now …`; then the per-bot `config.json` additions (`metrics.enabled/port/instance`, `web.root_user_ids` = Uhtoff's id); verification (`curl -s 127.0.0.1:9090/api/v1/targets` shows all up); rollback (`systemctl disable --now` + remove dirs); a note on moving to Hetzner (copy `/etc/prometheus` and the data dir).

- [ ] **Step 1:** Write the files. If `promtool` can be fetched locally (no root needed — tarball into the scratchpad), run `promtool check config ops/monitoring/prometheus.yml`; otherwise mark it inspection-only in the commit message.
- [ ] **Step 2: Commit** — `ops(monitoring): Prometheus + exporters install for the Plesk box`

### Verification (whole branch)

- `timeout 900 pipenv run python -m pytest tests/ -q -n auto > /tmp/lm-full.log 2>&1` (or the project's parallel runner per AGENTS.md); `pipenv run ruff check`; `pipenv run basedpyright bot/`; `cd frontend && npm run build && npx vitest run`.
- Local smoke: start the bot with `metrics.enabled` on a dev config, run a bang command in a test hunt, `curl -s 127.0.0.1:<port>/metrics | grep puzzbot_` shows the hunt-labelled series and no names.
- Hand-over: Russ runs `INSTALL.md` on the box; then push to staging (= test deploy), check the Load page on puzzbot.com.
