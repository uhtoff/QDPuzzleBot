# Current Spec — Unread puzzles list in the chat extension

Tool: Claude Code (handoff author)
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/bridge-cse_01AJEeojqyz2NtTEHJxCPLUx
Branch: `unread-list` (from `staging`; design committed at 7ba2175)
Target model: Opus for every phase (user's instruction; overrides the AGENTS.md Opus/Sonnet split)
Started: 2026-11-24
Status: ready for handoff — Phase 1 (tests)

Design (approved by the user, authoritative for behaviour and look):
`docs/superpowers/specs/2026-11-24-unread-puzzles-list-design.md`
Mockup (open in a browser; exact look, copy and interactions):
`docs/superpowers/specs/2026-11-24-unread-puzzles-list-mockup.html`
Where this spec pins a contract (names, payloads, message types) it wins over the design
doc; where it is silent, the design doc wins; the mockup wins on look only.

## Before you start (executing model)

- Execute **only the current phase**. Commit at the end of each phase, then bump `Status:`
  in `.ai/active/session-summary.md` and tick the phase there.
- On any unexpected failure invoke `superpowers:systematic-debugging` before changing
  anything.
- Before claiming a phase done invoke `superpowers:verification-before-completion` and
  paste the acceptance command output into `.ai/active/session-summary.md`.
- **Two-strikes rule:** if one acceptance command fails twice without a clear, understood
  fix, write `.ai/active/blocker.md` (what you ran, the output, what you tried) and STOP.
- Run commands in the foreground. Never background a test run.
- Environment: the worktree needs gitignored `config.json` and `google_secrets.json`
  copied from the main checkout (`/home/russ/projects/puzzbot/`) before pytest can import
  (otherwise conftest dies on MySQL access-denied, pytest exit 4). The extension needs
  `npm ci` in `extension/` once. If either is impossible where you run, that is a
  blocker — write `blocker.md`; do not skip the tests.
- Do not push. A push to `staging` deploys and restarts the bot.

## Goal

A folded, paginated list of the current hunt's chats with new messages at the top of the
extension side panel; peek at another chat without leaving the tab; green row for a
newly solved puzzle; unread state that survives restarts. One new read-only server
endpoint; no migration; no new extension permission.

## In scope

- Server: `bot/web/unread.py` (new, pure), three query functions in `bot/web/data.py`,
  route `POST /api/hunts/<uid>/unread` in `bot/web/api.py`.
- Extension: `src/lib/readMarkers.js`, `src/lib/unreadList.js` (new, pure); wiring in
  `src/background.js`; UI in `src/panel.html`, `src/panel.css`, `src/panel.js`;
  `src/lib/origin.js` (one path helper); `manifest.json` version → `1.2.0`.
- Tests for all of the pure/server parts.

## Out of scope (do not do)

- Any DB migration or server-side read state. Any use of a user's Discord token.
- Dashboard (React SPA) changes. Desktop-notification changes (`notify.js`, the
  notification branch of `handleMessage`).
- Mini-puzzle threads (no rows, not counted).
- Store listing / packaging / publishing. Firefox manifest script changes beyond what the
  version bump requires.
- Refactoring `background.js` or `panel.js` beyond the listed edits.

## Relevant files

Read only:
- `docs/superpowers/specs/2026-11-24-unread-puzzles-list-design.md`, `…-mockup.html`
- `AGENTS.md` (test harness section), `docs/agents/python.md`
- `tests/conftest.py` (`make_web_app`, `make_api_hunt`, `start_patches`, `stop_patches`)
- `tests/test_channel_reply_web.py` (POST route test pattern)
- `tests/test_hunt_puzzles_payload.py` (fetch_all dispatcher pattern)
- `tests/test_channel_activity_live_db.py` (live-DB pattern, teardown in `finally`)
- `migrations/027_message_bridge.sql` (`messages` columns)
- `bot/cogs/bridge.py` (`KIND_*`, `_message_payload`)
- `extension/src/lib/panelState.js`, `registry.js`, `composer.js`, `discordText.js`,
  `format.js`, `notify.js`, `api.js`, `extension/test/unread.test.js`

Write:
- `bot/web/unread.py` (new), `bot/web/data.py`, `bot/web/api.py`
- `tests/test_unread_markers.py`, `tests/test_unread_queries.py`,
  `tests/test_unread_route.py`, `tests/test_unread_counts_live_db.py` (all new)
- `extension/src/lib/readMarkers.js`, `extension/src/lib/unreadList.js` (new)
- `extension/test/readMarkers.test.js`, `extension/test/unreadList.test.js` (new)
- `extension/src/lib/origin.js`, `extension/test/origin.test.js` (one added case)
- `extension/src/background.js`, `extension/src/panel.html`, `extension/src/panel.css`,
  `extension/src/panel.js`, `extension/manifest.json`
- `extension/src/lib/unread.js` + `extension/test/unread.test.js`: delete in Phase 4
  **only if** nothing imports `createUnread` any more; keep `badgeText` (move it to
  `unreadList.js` and move its test cases with it, unchanged).

## Constraints

- Touch no file outside the Write list. If you believe you must, write `blocker.md`.
- No `innerHTML` anywhere in the panel; build DOM nodes (existing rule).
- Snowflakes cross JSON as **strings**; in JS compare them with `BigInt`, never `Number`.
- Server: ids from the request are untrusted — digits only, never interpolated into SQL;
  use `%s` placeholders (placeholders may be generated, values may not be inlined).
- `hunts.guild_id` is a `guilds` row id, not a Discord snowflake — do not compare it to
  one.
- No MariaDB-only SQL (CI runs MySQL 8.0).
- `basedpyright bot/` must stay at 0 errors; ruff F-rules clean. Never blind-apply
  `ruff --fix` for F401 on production modules.
- The extension must keep working against a dashboard without the endpoint: a 404/error
  from it hides the list and changes nothing else.

## Test constraints (inlined; these gate acceptance)

- Reuse the named helpers and seams; invent no harness machinery.
- NEVER write a loop that resolves state "until" a condition. If you think you need one,
  STOP and write `blocker.md`.
- NEVER modify `tests/conftest.py`, `pytest.ini`, or vitest config.
- Confirm every column / payload key exists before using it (grep the migration, the
  handler, or this spec). Do not guess field names.
- A test file must define or import every helper it calls; give helpers file-unique names.
- Every relationship (order, per-channel mapping, filter) is tested with **at least two
  instances** chosen so a swap, a sort, or an ignored argument fails.
- Patch where the name is looked up (`bot.web.api.data.…`, `bot.web.data.fetch_all`).
  Anything awaited is an `AsyncMock`.
- Text that renders is asserted as the exact string, plus the absence of the wrong one.
- Every run: `timeout`, output to a file, single statement, e.g.
  `timeout 180 pipenv run python -m pytest tests/test_unread_markers.py -q > /tmp/t.log 2>&1`
  and, from `extension/`, `timeout 120 npx vitest run test/readMarkers.test.js > /tmp/v.log 2>&1`.
- A test failing because the module/function does not exist yet is the right reason. An
  ImportError in conftest, a DB access error, or a vitest config error is NOT — fix the
  arrangement.

## Contracts (pinned)

### Python — `bot/web/unread.py` (pure; no DB, no Quart)

    DISCORD_EPOCH_MS = 1420070400000
    MAX_READ_ENTRIES = 500

    def snowflake_time(marker: int) -> datetime.datetime
        # naive UTC, matching messages.created_at / puzzles.solve_time

    def parse_markers(body) -> tuple[int, dict[int, int]] | None
        # body: {"baseline": "<digits>", "read": {"<digits>": "<digits>"}}
        # None when body is not a dict, baseline missing/non-digit-string, read present but
        # not a dict, any key/value not a digit string, or len(read) > MAX_READ_ENTRIES.
        # "read" may be absent -> {}. Ints (not strings) for baseline are rejected.

    def effective_markers(channel_ids, baseline, read, own_last) -> dict[int, int]
        # for each channel id: max(baseline, read.get(c, 0), own_last.get(c, 0))

    def build_channels(hunt, puzzles, guild_snowflake, markers, counts, lasts) -> list[dict]
        # hunt: hunt row dict (uses "name", "channel_id")
        # puzzles: list as returned by data.get_hunt_puzzles (uses "id","name","channel_id",
        #   "rounds"[].name,"solved","solution","solve_time" (ISO str or None),"sheet_url",
        #   "discord_url","parent_puzzle_id")
        # counts: {channel_id:int -> {"unread": int, "last_id": int}}
        # lasts:  {message_id:int -> {"id","author_name","content","created_at"}}
        # Output order: general first (if hunt has a channel_id), then puzzles in input order.
        # Skips puzzles with no channel_id and any with parent_puzzle_id set.

Each output entry, exactly these keys:

    {"channel_id": str, "kind": "general" | "puzzle", "puzzle_id": int | None,
     "name": str, "rounds": [str], "solved": bool, "solution": str | None,
     "newly_solved": bool, "sheet_url": str | None, "discord_url": str | None,
     "unread": int,
     "last": {"id": str, "author_name": str, "content": str, "created_at": str} | None}

- general: `name` = `f"{hunt['name']} (general)"` (same string `/hunts/<uid>/chat` uses),
  `puzzle_id` None, `rounds` [], `solved` False, `sheet_url` None, `discord_url`
  `https://discord.com/channels/{guild_snowflake}/{channel_id}` or None.
- `newly_solved` = solved and solve_time is not None and
  `datetime.fromisoformat(solve_time) > snowflake_time(markers[channel_id])`.
  `data._iso` emits a tz-aware string (`…+00:00`), so parse with `fromisoformat` and
  `.replace(tzinfo=None)` before comparing with the naive `snowflake_time`.
- `unread` = `counts.get(cid, {}).get("unread", 0)`; `last` = the `lasts` row for that
  count's `last_id`, with `id` stringified and `created_at` ISO, else None.

### Python — `bot/web/data.py` (three functions, mocked-`fetch_all` tests + one live test)

    async def get_own_last_message_ids(channel_ids, author_id) -> dict[int, int]
        # SELECT channel_id, MAX(id) ... FROM messages WHERE author_id=%s
        #   AND channel_id IN (%s,…) GROUP BY channel_id.  [] -> {} with NO query.
    async def get_unread_counts(markers: dict[int, int]) -> dict[int, dict]
        # ONE query: SELECT channel_id, COUNT(*) AS unread, MAX(id) AS last_id FROM messages
        #   WHERE kind = 0 AND ((channel_id=%s AND id>%s) OR (channel_id=%s AND id>%s) …)
        #   GROUP BY channel_id.   {} -> {} with NO query.
        # params are (cid, marker) pairs in dict order.
    async def get_messages_by_ids(ids) -> dict[int, dict]
        # SELECT id, author_name, content, created_at FROM messages WHERE id IN (…). [] -> {}.

`kind = 0` is `KIND_HUMAN` (bridge.py). Commands are kind 3 and so excluded by the same
filter.

### Python — route in `bot/web/api.py`

    @api_bp.route("/hunts/<uid>/unread", methods=["POST"])
    @login_required
    async def hunt_unread(uid)

1. `hunt, guild_or_status = await _load_visible_hunt(uid)`; on None return
   `{"error": "not_found_or_forbidden"}` with **404** in both the 404 and 403 cases (do
   not leak which).
2. `parsed = unread.parse_markers(await request.get_json(silent=True))`; None →
   `{"error": "bad_markers"}`, 400.
3. `puzzles = await data.get_hunt_puzzles(hunt, guild_snowflake)`; channel ids = general
   (if any) + top-level puzzles with a channel.
4. `own = await data.get_own_last_message_ids(ids, int(user["id"]))`
5. `markers = unread.effective_markers(ids, baseline, read, own)`
6. `counts = await data.get_unread_counts(markers)`
7. `lasts = await data.get_messages_by_ids([c["last_id"] for c in counts.values()])`
8. `return jsonify({"channels": unread.build_channels(hunt, puzzles, guild_snowflake, markers, counts, lasts)})`

It must pass the existing CSRF guard like the reply POST does; add nothing CSRF-specific.

### JS — `extension/src/lib/readMarkers.js` (pure)

    export const DISCORD_EPOCH_MS = 1420070400000n;
    export function snowflakeAt(ms)            // -> string; (BigInt(ms) - EPOCH) << 22n
    export function maxId(...ids)              // -> string | null; ignores null/undefined/""
    export function createMarkers(initial)     // initial: {baseline: string, read: {cid: id}} | undefined
      // returns:
      //   state()                 -> {baseline, read}   (plain, serialisable)
      //   ensureBaseline(nowMs)   -> true if it had none and set one (first run)
      //   effective(channelId)    -> string  max(baseline, read[channelId])
      //   look(channelId, newestId, nowMs) -> boolean changed
      //        sets read[channelId] = maxId(effective, newestId, snowflakeAt(nowMs))
      //   markAll(nowMs)          -> previous state() (for undo); baseline=snowflakeAt(nowMs), read={}
      //   restore(prevState)      -> void
      //   isUnread(channelId, messageId) -> boolean  BigInt(messageId) > BigInt(effective)
      //   request()               -> {baseline, read}  with read pruned to ids > baseline

### JS — `extension/src/lib/unreadList.js` (pure)

    export const PER_PAGE = 5;
    export function isListed(ch)               // (!ch.solved && ch.unread > 0) || ch.newly_solved
    export function activityId(ch)             // ch.last?.id ?? "0"   (sort key; see below)
    export function listRows(channels, viewingChannelId)
        // listed, minus the viewing channel, newest activity first. A newly_solved row
        // with no unread sorts by ch.solved_seq (see applyBoard) then by id.
    export function paginate(rows, page)       // -> {page, pages, from, to, total, slice, pad}
        // page clamped to [0, pages-1]; pad = PER_PAGE - slice.length when pages > 1 else 0
    export function totals(rows)               // -> {puzzles, messages, solved}
    export function applyMessage(channels, ev, {visible, markers, selfId})
        // -> {channels, known:boolean}. Unknown channel -> known:false, channels unchanged.
        // kind !== 0 -> unchanged. Visible channel or author_id === selfId -> unread 0.
        // else unread+1 and last replaced from ev.message {id, author_name, content, created_at}.
    export function clearChannel(channels, channelId)  // unread 0, newly_solved false
    export function clearAll(channels)                 // every channel likewise
    export function badgeCount(channels, trackedChannelIds) // sum unread over tracked ids
    export const badgeText                     // moved unchanged from lib/unread.js
    export function rowText(ch)                // "Solved: ANSWER" | "Author: content" | ""
    export function peekPuzzle(ch, huntUid)    // by-sheet-shaped puzzle for the panel:
        // {id: ch.puzzle_id, name, solved, solution, channel_id, discord_url, sheet_url,
        //  hunt_uid: huntUid, hunt_archived: false, sheet_mode: null,
        //  hunt_chat: ch.kind === "general", bridge_enabled: true}

Sorting rule, stated once: order by the larger of `last.id` and the snowflake of the
solve moment. The server does not send the solve time; a newly solved channel is treated
as "now" when it first arrives as newly solved — the background stamps
`solved_seq = snowflakeAt(Date.now())` on it at fetch-merge time and `listRows` sorts by
`maxId(last?.id, solved_seq)` descending. Keep the stamp across refetches for the same
channel while it stays newly solved.

### JS — `extension/src/lib/origin.js`

    export function huntUnreadPath(uid)  // "/api/hunts/" + encodeURIComponent(uid) + "/unread"

### Port protocol (background ⇄ panel), additions only

Background → panel:
- `{type:"unread", huntUid, rows, totals, undo}` — `rows` = `listRows(...)` for that
  port's hunt and viewing channel, `totals` = `totals(rows)`, `undo` = count of chats
  just marked read while Undo is available, else 0. `huntUid: null, rows: []` hides it.
- existing `{type:"puzzle", …}` snapshot gains `peek`: `null`, or
  `{name, channelId, unread}` describing the **tab's** puzzle while the panel shows a
  different chat.

Panel → background:
- `{type:"peek", windowId, channelId}` — show this chat; `channelId: null` = back to tab.
- `{type:"goto", windowId, channelId}` — go to that puzzle's tab.
- `{type:"markAllRead", windowId}` and `{type:"undoMarkAll", windowId}`.

Storage (`chrome.storage.local`): `readMarkers` = `{[origin]: {baseline, read}}`,
`unreadListOpen` = boolean (panel reads/writes it directly).

## Phase 1 — write ALL failing tests, commit, no production code

Create the six new test files (and add one case to `origin.test.js`). No production file
is created or edited in this phase — not even an empty module.

### 1a. `tests/test_unread_markers.py` (pure)

    import datetime
    from bot.web import unread

    SNOW_A = (1_700_000_000_000 - unread.DISCORD_EPOCH_MS) << 22   # 2023-11-14T22:13:20Z
    SNOW_B = SNOW_A + (60_000 << 22)                               # one minute later

    def test_snowflake_time_is_naive_utc():
        assert unread.snowflake_time(SNOW_A) == datetime.datetime(2023, 11, 14, 22, 13, 20)
        assert unread.snowflake_time(SNOW_B) == datetime.datetime(2023, 11, 14, 22, 14, 20)

    def test_parse_markers_accepts_digit_strings():
        assert unread.parse_markers({"baseline": "10", "read": {"5": "20", "6": "30"}}) == (10, {5: 20, 6: 30})
        assert unread.parse_markers({"baseline": "10"}) == (10, {})

    # one test each, each asserting `is None`:
    #   body None; body a list; baseline missing; baseline int 10; baseline "1x";
    #   read a list; read key "a"; read value 20 (int); read value "2 0";
    #   len(read) == unread.MAX_READ_ENTRIES + 1
    # and one asserting len(read) == MAX_READ_ENTRIES is accepted.

    def test_effective_markers_takes_the_largest_per_channel():
        out = unread.effective_markers([1, 2, 3, 4], baseline=100,
                                       read={1: 150, 2: 50}, own_last={2: 120, 3: 90, 4: 300})
        assert out == {1: 150, 2: 120, 3: 100, 4: 300}

`build_channels` tests — build inputs with these file-local helpers:

    def _puz(**kw):
        base = {"id": 1, "name": "Alpha", "channel_id": "900", "rounds": [{"name": "R1"}],
                "solved": False, "solution": None, "solve_time": None,
                "sheet_url": "https://docs.google.com/spreadsheets/d/x/edit#gid=1",
                "discord_url": "https://discord.com/channels/777/900", "parent_puzzle_id": None}
        return {**base, **kw}
    HUNT = {"name": "Saltmarsh", "channel_id": 800}

Before writing them, open `data.get_hunt_puzzles` and confirm each key in `_puz` is one it
emits (note `channel_id` is a **string** there; `counts`/`markers` are keyed by int — the
function must convert). Tests, each a separate function:

- general first with name `"Saltmarsh (general)"`, kind `"general"`, `puzzle_id is None`;
  two puzzles after it in input order (use ids 2 then 1 so a sort by id fails).
- hunt with `channel_id` None → no general entry.
- a puzzle with `channel_id` None and one with `parent_puzzle_id=5` are both absent while
  a normal sibling is present.
- counts: `{900: {"unread": 3, "last_id": 55}, 901: {"unread": 1, "last_id": 66}}` with
  lasts for 55 and 66 carrying **different** authors → each entry gets its own count and
  its own `last` (`id` is the string `"55"`), and a third channel with no count has
  `unread == 0` and `last is None`.
- `rounds` is `["R1", "R2"]` for a two-round puzzle (strings, in order).
- newly_solved: two solved puzzles with the same marker `SNOW_A`, one
  `solve_time` one minute after `snowflake_time(SNOW_A)` (→ True), one a minute before
  (→ False); an unsolved puzzle → False; solved with `solve_time None` → False. Produce
  the `solve_time` strings with the real `data._iso` so the format is the production one.
- exact key set of a puzzle entry equals the pinned set (compare `set(entry)`).

### 1b. `tests/test_unread_queries.py` (mocked `bot.web.data.fetch_all`)

    from unittest.mock import AsyncMock, patch
    from bot.web import data

- `get_own_last_message_ids([900, 901], 42)` with fetch_all returning
  `[{"channel_id": 900, "last_id": 7}, {"channel_id": 901, "last_id": 9}]` (use whatever
  alias you pin; state it in the test) → `{900: 7, 901: 9}`; assert the SQL passed contains
  `author_id` and `GROUP BY channel_id`, and params contain 42, 900 and 901.
- same with `[]` → `{}` and `fetch_all` **not awaited**.
- `get_unread_counts({900: 50, 901: 70})`: assert params are exactly `(900, 50, 901, 70)`
  (a swap of channel and marker, or of the two pairs' markers, fails), the SQL contains
  `kind = 0`, and the result maps both channels to `{"unread", "last_id"}` from two rows
  with different numbers.
- `get_unread_counts({})` → `{}`, no query.
- `get_messages_by_ids([55, 66])` → dict keyed by int id for two rows; `[]` → `{}`, no query.

`fetch_all` in `bot/web/data.py` is `async def` — patch with
`patch("bot.web.data.fetch_all", new=AsyncMock(return_value=[...]))`.

### 1c. `tests/test_unread_counts_live_db.py` (LIVE `puzzlebot_test`)

Mirror `tests/test_channel_activity_live_db.py`: module docstring saying it is live,
fixed fake channel ids `990000000000000061` / `…062`, guild `…063`, raw
`mydb.cursor()` INSERTs into `messages` (columns per migration 027: `id, channel_id,
guild_id, author_id, author_name, kind, content, created_at`), `DELETE … WHERE channel_id
IN (…)` in `finally`. Insert into channel 061: human ids 10, 20, 30 and a kind-3 id 40
and a kind-1 id 50; into 062: human ids 15, 25. Then

    out = await data.get_unread_counts({061: 10, 062: 15})   # use the real ints
    assert out == {061: {"unread": 2, "last_id": 30}, 062: {"unread": 1, "last_id": 25}}

and `get_own_last_message_ids` for an author who wrote id 20 in 061 only → `{061: 20}`.
`tests/test_puzzle_lookup_live_db.py` is the existing live test that calls `bot.web.data`
functions for real — copy how it arranges the `data` connection. If `data.fetch_all`
cannot run against `puzzlebot_test` with what that file does, write `blocker.md` — do
not build a pool fixture.

### 1d. `tests/test_unread_route.py`

Use `make_web_app("api")`, `start_patches`/`stop_patches`, and the session patch from
`test_channel_reply_web.py` (`patch("bot.web.auth.session", {"user": {"id": 1, "username": "t"}})`).
Patch `bot.web.api._load_visible_hunt`, `bot.web.api.data.get_hunt_puzzles`,
`…get_own_last_message_ids`, `…get_unread_counts`, `…get_messages_by_ids` with AsyncMocks.
Check how that file gets past the CSRF guard for POST (it uses a bare app with only the
blueprint, so the `create_app` guard is absent) and do the same.

- 200 happy path: two puzzles (channels "900","901") + general 800; own-last `{901: 500}`;
  body `{"baseline": "100", "read": {"900": "300"}}` → assert `get_unread_counts` was
  awaited with exactly `{800: 100, 900: 300, 901: 500}`, `get_own_last_message_ids` with
  the three channel ids and user id `1`, and the JSON `channels` has three entries in
  order general, 900, 901 with the counts the mock returned.
- `_load_visible_hunt` → `(None, 404)` → 404 `not_found_or_forbidden`; `(None, 403)` →
  **also 404**; in both, `get_hunt_puzzles` not awaited.
- body `{"baseline": 5}` → 400 `bad_markers`, `get_unread_counts` not awaited.
- GET on the URL → 405.

### 1e. `extension/test/readMarkers.test.js` (vitest, same style as `unread.test.js`)

- `snowflakeAt(1700000000000)` equals `String((1700000000000n - 1420070400000n) << 22n)`;
  a later ms gives a larger BigInt.
- `maxId("9", "10")` is `"10"` (string compare would say "9"); ignores null/""; all empty → null.
- `ensureBaseline` returns true once then false; baseline unchanged by the second call.
- `effective`: baseline "100", read {a:"150", b:"50"} → a "150", b "100", c "100".
- `look("a", "120", ms)` where snowflakeAt(ms) > 120 stores the now-snowflake, not "120";
  with `newestId` above now, stores `newestId`; returns false when nothing changes.
- `isUnread`: ids one above / equal to the marker, including a pair that differs only
  beyond 2^53 (e.g. "9007199254740993" vs "9007199254740992").
- `markAll` returns the previous state, empties `read`, raises baseline; `restore(prev)`
  brings back both channels' markers exactly.
- `request()` drops `read` entries ≤ baseline and keeps those above.

### 1f. `extension/test/unreadList.test.js`

Helper `ch(over)` building a channel entry with all pinned keys. Cases:

- `isListed`: unsolved+unread → true; unsolved+0 → false; solved+unread, not newly → false;
  newly_solved+0 → true.
- `listRows`: three listed channels with `last.id` "30","10","20" → order 30,20,10; the
  viewing channel is omitted; ids compared numerically ("9" vs "10").
- newly solved row with `solved_seq` newer than every `last.id` sorts first.
- `paginate`: 12 rows → page 0 `{from:1,to:5,pages:3,pad:0}`, page 2 `{from:11,to:12,pad:3}`,
  page 9 clamps to 2; 3 rows → `pages:1, pad:0`.
- `totals`: `{puzzles, messages, solved}` over two normal rows (3 and 4 unread) and one
  newly solved → `{puzzles:3, messages:7, solved:1}` (pin whether a solved row's unread
  counts toward `messages`: it does).
- `applyMessage`: human message to a known hidden channel → unread+1, `last` replaced with
  that message's fields, **other channel untouched**; kind 3 and kind 1 → unchanged;
  visible channel → unread 0; `author_id === selfId` → unread 0; unknown channel →
  `known:false`.
- `clearChannel` clears one and leaves a sibling; `clearAll` clears both and drops
  `newly_solved`.
- `badgeCount`: channels a:2, b:5, c:1 with tracked `["a","c"]` → 3.
- `badgeText`: move the existing cases from `unread.test.js` verbatim.
- `rowText`: `"Solved: PARADIDDLE"` for newly solved; `"Mina: grid refs are OS"` otherwise;
  `""` with no `last`; and the solved row's text does **not** contain the last author.
- `peekPuzzle`: general → `hunt_chat: true`, `id: null`; puzzle → `hunt_chat: false`,
  `id` = puzzle_id, `hunt_uid` as given, `hunt_archived: false`, `bridge_enabled: true`.

### 1g. `extension/test/origin.test.js`

Add: `huntUnreadPath("a b/c")` === `"/api/hunts/a%20b%2Fc/unread"`.

### Phase 1 acceptance

    timeout 180 pipenv run python -m pytest tests/test_unread_markers.py tests/test_unread_queries.py tests/test_unread_route.py tests/test_unread_counts_live_db.py -q > /tmp/unread-py.log 2>&1
    (from extension/) timeout 120 npx vitest run test/readMarkers.test.js test/unreadList.test.js test/origin.test.js > /tmp/unread-js.log 2>&1

Both exit non-zero. In the logs every failure is an ImportError/AttributeError for
`bot.web.unread` / the three `data.get_*` names / a 404-or-405 for the missing route, or
a vitest "Failed to resolve import"/"is not a function" for the new modules. No conftest
error, no DB access error, no syntax error. Also confirm the **full** suites still
collect: `timeout 300 pipenv run python -m pytest tests/ -q > /tmp/full-py.log 2>&1`
fails only in the four new files, and `timeout 180 npx vitest run > /tmp/full-js.log 2>&1`
only in the three touched ones. Commit: `test(unread): failing tests for the unread
puzzles list`.

## Phase 2 — server

1. Create `bot/web/unread.py` to the contract. Standard library only.
2. In `bot/web/data.py`, after `get_channel_messages`, add the three query functions.
3. In `bot/web/api.py`, add `hunt_unread` directly after `hunt_chat`; import `unread`
   alongside the existing `from . import …` line.
4. Do not change `get_hunt_puzzles`.

Acceptance:

    timeout 180 pipenv run python -m pytest tests/test_unread_markers.py tests/test_unread_queries.py tests/test_unread_route.py tests/test_unread_counts_live_db.py -q > /tmp/unread-py.log 2>&1   # exit 0
    timeout 300 pipenv run python -m pytest tests/ -q > /tmp/full-py.log 2>&1                 # exit 0
    pipenv run ruff check > /tmp/ruff.log 2>&1                                               # exit 0
    pipenv run basedpyright bot/ > /tmp/pyright.log 2>&1                                     # 0 errors

Mutation check (do, then restore by editing back): change `kind = 0` to `kind >= 0` → the
live test goes red; swap `max` for `min` in `effective_markers` → the marker test goes
red. Commit: `feat(web): unread summary endpoint for the chat extension`.

## Phase 3 — extension pure modules

1. Create `src/lib/readMarkers.js` and `src/lib/unreadList.js` to the contract.
2. Add `huntUnreadPath` to `src/lib/origin.js`.
3. Move `badgeText` (function + its tests) from `unread.js`/`unread.test.js`; leave
   `createUnread` and its tests in place for now.

Acceptance: `timeout 180 npx vitest run > /tmp/full-js.log 2>&1` exits 0. Mutation: make
`maxId` compare as strings → red; make `listRows` keep the viewing channel → red.
Commit: `feat(extension): read markers and unread list logic`.

## Phase 4 — background wiring (`src/background.js`)

No test runner covers this file. Keep each edit small; verify by hand in Phase 6.

1. State: `markers` (from `chrome.storage.local.readMarkers[origin]`, `ensureBaseline(Date.now())`
   on first load, persisted on every change); `huntCache: Map<huntUid, channels[]>`;
   `peeks: Map<port, channelId>`; `portHunt: Map<port, huntUid>` (last hunt shown);
   `misses: Set<channelId>`; `undo: {prev, count, timer} | null`.
2. `fetchUnread(huntUid)`: single-flight per hunt; `apiSend(huntUnreadPath(uid), "POST", markers.request())`;
   on `error`/`authRequired` delete the cache entry (list hides); on success store
   `res.channels`, carry over existing `solved_seq` stamps and stamp new `newly_solved`
   ones, clear `misses`, then `pushUnread()`.
3. `pushUnread()`: for each port, hunt = `portHunt`, viewing = the port's peek channel or
   its active tab's `channel_id`; post the `unread` message. Then `updateBadge()`.
4. `updateBadge()`: `badgeText(badgeCount(all cached channels, channel ids with an open tab))`.
   Remove `createUnread` usage (`unread`, `unreadEntries`, `reconcileUnread`'s counting);
   keep `reconcileUnread`'s call sites by pointing them at a function that marks visible
   channels looked-at (`markers.look(cid, newestKnownId, Date.now())`, `clearChannel`) and
   calls `pushUnread()`.
5. Socket `onmessage`: also accept `ev.type === "board"` → debounce 1500 ms → `fetchUnread(ev.uid)`
   if that hunt is cached or shown by a port. (`ws_activity` already forwards `board`
   events — shape `{type:"board", uid, guild_id}` — to every socket that may see the
   hunt; the extension currently drops them.) On `message`: `applyMessage` against each cached hunt; if no hunt knows
   the channel and it is not in `misses`, refetch the hunts ports are showing and add the
   channel to `misses` if still unknown. `selfId`: leave `null` unless an existing API
   response already gives the user's Discord id — do not add an endpoint for it.
   Leave the notification branch of `handleMessage` as is, but it must no longer depend
   on `unread.onEvent`'s return value: notify when the channel has an open tab and is not
   visible (the old `isTracked` && not-visible condition).
6. `setSocket(true)` / worker `ready`: refetch every hunt in `portHunt`.
7. Port messages (`onConnect` handler): handle `peek`, `goto`, `markAllRead`,
   `undoMarkAll` per the protocol. `peek`: set/clear `peeks`, mark the channel looked-at,
   post a `puzzle` snapshot built from `peekPuzzle(ch, huntUid)` with `state:"chat"` and
   `peek:{name, channelId, unread}` for the tab's puzzle; when cleared, `refreshTab(tab, port)`.
   `goto`: tab = `registry.tabsForChannel(cid)[0]` → `focusTab`; else `chrome.tabs.create`
   with the channel's `sheet_url`, or `<origin>/hunts/<uid>` when it has none or is general;
   clear the peek. `markAllRead`: `prev = markers.markAll(now)`, `clearAll` on that hunt's
   cache, `undo = {prev, count, timer: 8000ms}`; `undoMarkAll`: `markers.restore(prev)` then
   `fetchUnread`.
8. `refreshTab` delivery and `chrome.tabs.onActivated`: a tab activation in a window
   clears that window's ports' peeks (panel follows the tab). In `snapshot` add
   `peek: null`. Set `portHunt` from the delivered puzzle's `hunt_uid` when present and
   `fetchUnread` if that hunt is not cached.
9. Origin change / `reset` paths: clear `huntCache`, `peeks`, `misses`; reload markers for
   the new origin.
10. If `createUnread` is now unused: delete `src/lib/unread.js` and `test/unread.test.js`.

Acceptance: `timeout 180 npx vitest run > /tmp/full-js.log 2>&1` exits 0;
`grep -n "createUnread\|unreadEntries" extension/src` prints nothing;
`node --check extension/src/background.js` exits 0 (if `--check` rejects ESM imports, use
`node --input-type=module --check < extension/src/background.js`). Commit:
`feat(extension): background keeps whole-hunt unread state`.

## Phase 5 — panel UI

1. `panel.html`: after `<header id="head">` add `<div id="peek" hidden></div>` and
   `<section id="unread" hidden></section>`, in that order, before `#notice`.
2. `panel.css`: port the mockup's `.peek`, `.unread`, `.u-*`, `.badge`, `.chip-ok` rules,
   renamed only where they collide; colours as CSS variables with light/dark via
   `color-scheme` (the panel already declares `light dark`) — use `light-dark()` only if
   `minimum_chrome_version` 116 supports it (it does not: it needs 123), so use a
   `@media (prefers-color-scheme: dark)` block instead.
3. `panel.js`:
   - handle `msg.type === "unread"`: keep `{huntUid, rows, totals, undo}`; render.
   - render exactly as the mockup: folded strip (chevron, "New in N puzzles · M", green
     "✓ K solved" chip), open list (rows via `paginate`, padded last page), footer
     ("✓ Mark all read" left, `‹ from–to of total ›` right when pages > 1), undo strip
     "Marked N chats read" + "Undo" when `undo > 0` and no rows. Singular: "1 puzzle",
     "1 chat".
   - row second line: `rowText(ch)` rendered through the existing `appendInline` so
     mentions/emoji match the chat, single line, ellipsis via CSS.
   - row: click → `peek`; ctrl/meta-click, middle-click (`auxclick`, button 1, with
     `mousedown` preventDefault for button 1) and the `↗` button → `goto`. The `↗` is a
     sibling button, not nested in the row button.
   - fold: read/write `chrome.storage.local.unreadListOpen`, default false; page resets to
     0 when `rows[0]` changes to a different channel.
   - peek bar from `msg.peek` on the `puzzle` snapshot: "Looking at a different chat from
     your tab", "Go to puzzle ↗" (→ `goto` current channel), "← Back to <name>" with a
     count badge when `unread > 0` (→ `peek` null). Hidden when `peek` is null.
   - `renderHead`: when `puzzle.solved` and `puzzle.solution`, show
     "✓ Solved · <solution>" chip instead of " (solved)"; with no solution keep " (solved)".
   - `chrome.tabs.onActivated` already re-asks state; nothing more.
4. `manifest.json` version `1.2.0`. It is the only source file carrying `1.1.0`; leave
   `package-lock.json` and everything under `store/` alone.

Acceptance: `timeout 180 npx vitest run > /tmp/full-js.log 2>&1` exits 0 (including
`firefoxManifest.test.js`); `grep -n "innerHTML" extension/src/panel.js` prints nothing.
Commit: `feat(extension): unread puzzles list, peek bar and solved rows in the panel`.

## Phase 6 — verification and report (no code unless a defect is found)

Automated, all must exit 0: full pytest, `ruff check`, `basedpyright bot/`, full vitest.

Manual (inspection-only layer — say so in the report; do not imply it is test-covered).
If you cannot load the extension in a browser, list these as NOT RUN:
load unpacked `extension/` in Chrome against the test dashboard; first run shows no list;
a message in another puzzle's channel shows the folded strip count; open → row with
author and text; click peeks and the peek bar appears; Back returns; ctrl-click and ↗ go
to the tab (existing tab focused, otherwise sheet opened); switching browser tab drops
the peek; Mark all read then Undo; solving a puzzle gives the green row with the answer
and the strip chip, and it disappears for good once looked at; restart the browser →
unread survives; point the extension at a dashboard without the endpoint → no list, chat
still works; repeat the core path in Firefox.

Write the result into `.ai/active/session-summary.md` (`Status: ready for handoff —
Phase 6 complete @ <hash>`), listing: what changed, commands run with results, what was
verified by hand vs not run, open risks. Do not push, do not merge.
