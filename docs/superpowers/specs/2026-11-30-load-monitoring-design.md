# Load monitoring — design

Date: 2026-11-30 · Status: draft for approval
Companion: `2026-11-30-helper-access-design-notes.md` (the root/helper panel, a later project)

## Intent

We keep having to reason about load without numbers:

- **DB connections.** One MariaDB (`max_connections` 300) is shared by Plesk, the test bot and the
  live bot; the bot now opens one connection per thread (2026-11-28 wedge fix).
- **Google API quota.** One service account serves every team; the Sheets per-minute quota was hit
  at a 4-team GPH start (now 300/min on cardboard-meldon).
- **Google Workspace terms change.** Before 2027-04-01 the 300/min may revert to Standard. Deciding
  what to do needs our *real peak minute* — we cannot answer that today.
- **Discord structure caps** (50 categories, 500 channels, 250 roles per server) — hit before.

Goal: record what the bot does, attributed to **hunt** and **server**, plus the shared resources
(MariaDB, the host), and show it to the bot operator (Russ, Discord account Uhtoff) in the dashboard.

## Goals

- Global, per-server and per-hunt views of load over time (1h / 6h / 24h / 7d / 30d).
- Limits drawn on the graphs where one exists (Sheets 300/min, DB connections 300, Discord caps).
- Keeps recording when the bot is wedged or down (MariaDB + host series continue; the bot's own
  series show a gap).
- Covers both bot instances (test and live) on the Plesk box, labelled.

## Non-goals

- **Alerts** (DMs, thresholds) — deferred; may not be needed.
- Helper access, spoiler-free board, hunt settings for non-team mods — separate project (companion doc).
- Per-user tracking. Nothing is labelled by Discord user.
- Monitoring the Hetzner box or other sites.

## Anti-goals

- **No answers, puzzle names, channel names or message content in any metric or label.** Labels are
  ids only (hunt uid, guild snowflake). The metrics store must be safe to look at during a hunt.
- No PromQL from the browser: the dashboard never forwards arbitrary queries to Prometheus.
- No measurable slowdown: counting must be in-memory increments, never a DB write per event.
- Must not make the bot fail to start or run if Prometheus / the metrics port is unavailable.

## Approaches considered

1. **Count in the bot, store per-minute rows in our own table.** Simple deploy; but we write the
   storage, rollup, pruning and query code ourselves, and nothing is recorded while the bot is wedged.
2. **Parse logs.** Same in-bot attribution work, fiddly parsing of Plesk logs. Rejected.
3. **External monitoring only (Prometheus/Grafana/Netdata).** Cannot attribute to hunts without the
   same in-bot counting; graphs live outside the dashboard.
4. **Hybrid — bot counts, Prometheus stores (CHOSEN by Russ).** The bot exposes counters with
   hunt/guild labels on a localhost endpoint; Prometheus on the Plesk AlmaLinux box scrapes it
   (both instances) plus `mysqld_exporter` and `node_exporter`. The dashboard's Load page asks
   Prometheus for a fixed set of queries over localhost. Robust to bot wedges, least code.

## Constraints

- Host: Plesk AlmaLinux box (root available to Russ; agents cannot run sudo — the install is a
  hand-over script Russ runs). puzzbot may later move to Hetzner; keep the Prometheus config + data
  dir portable.
- Bot web runs on Quart inside the bot process (`bot/web/__init__.py:create_app`). Deploy is
  push-triggered (`deploy.sh`: pipenv sync → migrate → restart); staging → test, main → live.
- CI gates on `basedpyright bot/`, ruff, pytest. MySQL 8 in CI, MariaDB in prod.
- RAM on the box: budget ~300 MB for Prometheus + exporters.

## Design

### 1. Attribution (the main in-bot work)

A `contextvars`-based **usage context** (`bot/core/usage.py`, new) holding `guild` (snowflake) and
`hunt` (uid), both optional. `asyncio.to_thread` copies the context, so work pushed to worker threads
keeps its labels.

Set it at the entry points:

- **Bang commands**: a global `before_invoke` (or equivalent) resolves the guild from `ctx.guild` and
  the hunt from the channel where the existing lookup already does it.
- **Web routes**: guild/hunt are set where the route resolves them today
  (`_load_visible_hunt`, `_resolve_visible_hunt`, `require_organiser` callers, etc.).
- **Background loops / listeners** (sheet activity, voice sweep, reconcile, table reconcile,
  hub archive, Drive-share reconcile, on_message activity): set per-iteration for the hunt being
  worked on.

Unset fields are recorded as `"none"`, so unattributed load is visible rather than lost. A test
should pin that the main entry points set it (a sample per kind).

### 2. What is counted

Bot-side series (exposed by the bot, labelled `instance` by Prometheus, plus `guild`, `hunt`):

| Series | Where counted | Notes |
|---|---|---|
| `puzzbot_google_requests_total{api, outcome}` | `bot/utils/gsheets.py:_execute` (the single chokepoint for sync and async calls) | `api` = sheets / drive / other from the request URI; `outcome` = ok / 429 / 5xx / error |
| `puzzbot_google_retry_seconds_total` | `execute_sync` / `execute_with_retry` backoff | time spent waiting on retries |
| `puzzbot_db_queries_total` | `MySQLReconnector.cursor` / `dict_cursor` (wrap the cursor's `execute`/`executemany`) | covers helpers and direct cursor users |
| `puzzbot_db_query_seconds` (histogram, no hunt label) | same | latency; guild/hunt labels dropped to keep cardinality small |
| `puzzbot_db_connections_open` (gauge) | `MySQLReconnector._connect` / close | connections this process holds, across all threads |
| `puzzbot_discord_requests_total{outcome}` | wrap discord.py's HTTP client request | guild label from the route's guild id where present; 429s counted |
| `puzzbot_web_requests_total{route, status}` + `puzzbot_web_request_seconds` | Quart before/after request hooks | `route` = URL rule, never the raw path |
| `puzzbot_activity_events_total{kind}` | where `puzzle_activity_slots` is incremented | chat / sheet_edit |
| `puzzbot_discord_guild_count{kind}` (gauge, computed at scrape) | custom collector over the bot's cache | kind = categories / channels / roles, per guild; limits 50/500/250 |
| process CPU / memory | `prometheus_client` default process collector | |

From exporters: MariaDB `Threads_connected`, `max_connections`, `Questions` (whole server, all
clients); host memory / CPU / disk.

### 3. Exposure

- Dependency: `prometheus_client` (Pipfile `[packages]`).
- The bot starts the metrics HTTP server in its own thread on `127.0.0.1:<config metrics.port>`.
  Config keys (in `config.json.dist`): `metrics.enabled` (default false), `metrics.port`
  (test and live must differ), `metrics.prometheus_url` (e.g. `http://127.0.0.1:9090`).
- Failure to bind logs a warning and carries on.

### 4. Prometheus on the Plesk box

- Prometheus, `mysqld_exporter`, `node_exporter` from official release tarballs, as systemd services,
  all bound to `127.0.0.1`. Scrape every 15 s. Retention 90 days.
- `mysqld_exporter` uses its own MariaDB user (PROCESS, REPLICATION CLIENT, SELECT on
  performance_schema) — no access to puzzbot tables.
- Delivered as `ops/monitoring/` in the repo: `prometheus.yml`, systemd unit files, and an
  `INSTALL.md` with one copy-paste root block Russ runs, gated by a config check
  (`promtool check config`) before starting services.
- Plesk's own Monitoring extension (Grafana) may already exist on the box — check, don't collide on
  ports.

### 5. Dashboard: root-only Load page

- Root identity: config `web.root_user_ids` (list of Discord user ids; Russ's Uhtoff id). Checked
  server-side on every Load API call; non-root gets 404 (don't advertise it).
- **Each dashboard shows its own bot** (decided by Russ): puzzbot.com shows the test bot's servers
  and hunts, quarantinedecrypters.com shows live's — each resolves only its own names. **Shared
  resources** (Google calls vs the 300/min quota, MariaDB connections vs `max_connections`, the
  host) appear on both dashboards, **split per bot plus the total**. The bot knows its own
  `instance` label from config (`metrics.instance`, e.g. `test` / `live`).
- API: `GET /api/root/load?view=global|guild|hunt&id=…&range=1h|6h|24h|7d|30d`.
  The server maps `view` to a **fixed whitelist** of PromQL templates, fills in validated ids, calls
  Prometheus `query_range` with a step suited to the range, and returns plain series JSON.
- Page (route in the SPA, menu item only for root):
  - **Global**: Google calls/min (stacked by api) with the 300/min line; 429s; DB connections —
    this bot's and MariaDB's total vs `max_connections`; DB queries/s; process memory; host memory;
    Discord API requests/s for this bot against Discord's global 50/s per-bot limit, plus 429s.
  - **Servers table**: every guild the bot is in — name, hunts, categories n/50, channels n/500,
    roles n/250, peak Google calls/min and DB queries over the range; click → per-server view.
  - **Per server**: the same graphs filtered to the guild, plus its hunts listed → per-hunt view.
  - **Per hunt**: Google calls/min, DB queries, activity events, web requests for that hunt.
  - Prometheus unreachable → the page says so; it does not error the rest of the dashboard.
- Server/hunt *names* are resolved by the bot at request time for the operator's display only; they
  never enter Prometheus.
- Charts: small, no heavy charting library; follow the existing activity-sparkline style where it fits.

## Decided by Russ

- Approach 4 (hybrid, Prometheus on the Plesk AlmaLinux box).
- Per-hunt **and** per-server views; global for shared limits.
- No alerts for now.
- Linked to his Uhtoff Discord account.
- Monitoring first; helper/root panel later.
- Each dashboard shows its own bot; shared-resource graphs show each bot and the total, on both.
- No whole-hunt (all teams of a multi-team hunt summed) view: the global graphs answer that, and the
  Discord limits are per server anyway.

## Calls made after the builder check (Claude's, for Russ to check)

- **Google quota is counted across both instances.** Test and live share the service account, so the
  global Google graph sums both bots against the 300/min line, split by instance. Google account
  linking uses users' own OAuth tokens (a different quota) and is excluded. Google Cloud console's
  quota graph is the independent cross-check for anything that bypasses `_execute`.
- **Restarts and the port.** Both bots run on the Plesk box (test under `systemctl --user`). Every
  push restarts, and an old process can still hold the metrics port briefly, so binding retries for
  up to 60 s before giving up with a warning. Prometheus targets are static (two localhost ports).
- **The hunt label is one hunt row's uid.** In a multi-team hunt each team server has its own row,
  so the per-hunt view is one team. Work the bot does on the hub (archive-to-hub, the lobby) is
  labelled with the hub's guild and the hunt row it acts on. Rows with no uid use `id:<row id>`.
- **The UI goes in the existing SPA**, deployed by the same push. `/api/me` may carry an `is_root`
  flag to show the menu item. The 404 on the data API is defence in depth, not secrecy.

## Left to the builder

- Exact chart rendering; exact PromQL; bucket boundaries for the latency histogram.
- How each background loop sets the usage context (one helper, used consistently).
- Whether the Discord HTTP wrap is via subclass or monkey-patch, provided it survives a discord.py
  minor upgrade or fails loudly in a test.
