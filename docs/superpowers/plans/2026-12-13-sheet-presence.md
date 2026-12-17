# Sheet Presence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each puzzle row on the hunt board shows how many people have that puzzle's sheet (or matched puzzle page) as the front tab in a window, reported live by the Puzzle Chat extension.

**Architecture:** The extension sends its full set of front-tab puzzle channel ids over the existing `/api/ws/activity` websocket whenever it changes and on every (re)connect. The server validates each id, keeps an in-memory per-connection tally (`bot/core/sheet_presence.py`, modelled on `bot/core/voice_presence.py`), drops a connection's claims when its socket closes, and publishes a `presence` event per changed channel. The board payload carries `presence_count`; the SPA applies `presence` events in place exactly like `voice` events and shows a badge.

**Tech Stack:** Python 3.12 / Quart websocket / discord.py; React + Mantine + vitest (frontend); Chrome MV3 service worker + vitest (extension).

**Spec:** `docs/superpowers/specs/2026-12-13-sheet-presence-design.md`

## Global Constraints

- No migration, no schema change. Presence is in memory only.
- The board shows the **count only**. Names / user ids are never sent to any browser.
- Each person counts **once per puzzle**, however many windows, tabs or browsers show it.
- Only a puzzle's sheet or a puzzle page matched to it counts. Board tabs, drawer tabs and the hunt's own spreadsheet count nowhere. No hunt-level presence badge.
- No idle drop-off.
- A presence change never triggers a board refetch.
- Websocket visibility stays default-deny: `presence` events go only to users who can see that puzzle's text channel.
- Extension: no new permissions.
- Before any push: `pipenv run basedpyright bot/` must report 0 errors (CI gate).
- Test commands: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/test.log 2>&1`; frontend `cd frontend && timeout 180 npx vitest run <files> > /tmp/fe.log 2>&1`; extension `cd extension && timeout 180 npx vitest run <files> > /tmp/ext.log 2>&1`.
- Worktree: before the first pytest run, copy the gitignored `config.json` and `google_secrets.json` from the main checkout (`/home/russ/projects/puzzbot/`) into the worktree root. A fresh worktree has no `frontend/node_modules` or `extension/node_modules`: symlink the main checkout's (`ln -s /home/russ/projects/puzzbot/frontend/node_modules frontend/node_modules`, same for `extension`) for the run and remove the symlinks before committing.

## Review Focus

1. **Malformed inbound frames** (invalid JSON, `channels` not a list, non-digit strings, ints, 500 ids) — the socket must stay open and keep sending events; bad ids ignored, list capped at 20. Test in Task 2.
2. **Two connections for one user on the same puzzle** — count is 1; closing one connection leaves 1; closing both gives 0. Test in Task 1.
3. **A claim on a puzzle the user cannot see** (other team's hunt, or a hunt general channel) — not tallied, no event. Test in Task 2.
4. **Server restart / reconnect** — the extension sends its set on every socket open, even when it equals the last set sent on the previous socket. Test in Task 5.
5. **A window closing or a tab moving between windows** — the set is recomputed (one puzzle drops off; the moved tab's puzzle is still counted if it is front in the new window). Covered by the triggers wired in Task 5 and the pure `presenceChannels` test.

---

### Task 1: In-memory presence tally

**Files:**
- Create: `bot/core/sheet_presence.py`
- Test: `tests/test_sheet_presence.py`

**Interfaces:**
- Produces:
  - `set_channels(conn: object, user_id: int, channels: dict[int, int]) -> list[int]` — replace this connection's claims with `channels` (puzzle text channel id → Discord guild snowflake). Returns channel ids whose distinct-user count changed.
  - `drop(conn: object) -> list[int]` — remove the connection; returns channels whose count changed.
  - `claimed(conn: object) -> set[int]` — the channel ids this connection currently holds (for revalidation).
  - `count(channel_id: int) -> int` — distinct users on the channel.
  - `users(channel_id: int) -> set[int]` — distinct user ids (server-side only; for future names).
  - `event_for(channel_id: int) -> dict | None` — `{"type": "presence", "guild_id": <int>, "channel_id": "<str>", "presence_count": <int>}`, or None if the guild is unknown.
  - `reset() -> None` — clear everything (tests).

- [ ] **Step 1: Write the failing tests** in `tests/test_sheet_presence.py` (autouse fixture calls `reset()` before and after):
  - `test_one_user_two_connections_same_puzzle_counts_once`: `set_channels("a", 1, {10: 7})`, `set_channels("b", 1, {10: 7})` → `count(10) == 1`; `drop("a")` → `count(10) == 1`; `drop("b")` → `count(10) == 0`.
  - `test_two_users_count_two_and_change_lists`: `set_channels("a", 1, {10: 7}) == [10]`; `set_channels("b", 2, {10: 7}) == [10]`; `count(10) == 2`; a second identical `set_channels("b", 2, {10: 7}) == []`.
  - `test_replacing_a_set_moves_the_user`: `set_channels("a", 1, {10: 7})` then `sorted(set_channels("a", 1, {11: 7})) == [10, 11]`; `count(10) == 0`, `count(11) == 1`.
  - `test_same_user_second_connection_adds_no_change`: user 1 on 10 via "a"; `set_channels("b", 1, {10: 7}) == []` (count stayed 1).
  - `test_event_for_shape`: after `set_channels("a", 1, {10: 7})`, `event_for(10) == {"type": "presence", "guild_id": 7, "channel_id": "10", "presence_count": 1}`; after `drop("a")`, `event_for(10)["presence_count"] == 0`; `event_for(999) is None`.
  - `test_users_and_claimed`: `users(10) == {1, 2}` with two users; `claimed("a") == {10}`; `claimed("zzz") == set()`.

- [ ] **Step 2: Run to verify failure** — `timeout 180 pipenv run python -m pytest tests/test_sheet_presence.py -q > /tmp/test.log 2>&1` → ModuleNotFoundError.

- [ ] **Step 3: Implement** `bot/core/sheet_presence.py`: module-level `_conns: dict[object, tuple[int, set[int]]]` and `_guilds: dict[int, int]` (channel → guild, kept after the count drops to 0 so `event_for` can still report 0). Compute "changed" by comparing `count()` per affected channel before/after. Module docstring: in-memory, nothing persisted, mirrors `voice_presence`.

- [ ] **Step 4: Run to verify pass** — same command, all pass.

- [ ] **Step 5: Commit** — `git add bot/core/sheet_presence.py tests/test_sheet_presence.py && git commit -m "feat(presence): in-memory per-puzzle sheet presence tally"`

---

### Task 2: Websocket receives presence, validates, publishes

**Files:**
- Modify: `bot/web/api.py` (`ws_activity` ~line 1450; `_ws_event_visible` ~line 1361)
- Test: `tests/test_sheet_presence_ws.py`

**Interfaces:**
- Consumes: Task 1 (`set_channels`, `drop`, `claimed`, `event_for`); `events.publish(event)`; `bot_app().bot`; `get_or_fetch_member`; `PuzzleJsonDb.get_by_attr(channel_id=...)` (blocking — call via `asyncio.to_thread`).
- Produces:
  - `async def _presence_allowed(raw: object, user_id: int, membership: set[int]) -> dict[int, int]` in `bot/web/api.py` — from a raw `channels` value returns the allowed `{channel_id: guild_snowflake}`. Rules: not a list → `{}`; keep only `str` items that are `isdigit()`; dedupe; take the first **20**; `bot.get_channel(int(cid))` must exist; its `guild.id` in `membership`; a puzzle row must exist with that `channel_id` (so a hunt general channel is rejected); `channel.permissions_for(member).view_channel` must be true.
  - Inbound frame: `{"type": "presence", "channels": ["<id>", ...]}`. Anything else (bad JSON, other type) is ignored.
  - `_ws_event_visible` returns the `_activity_event_visible` result for `"presence"` (add it to the `voice` tuple).

- [ ] **Step 1: Write the failing tests** in `tests/test_sheet_presence_ws.py`. Reuse the harness style of `tests/test_web_hardening_lows.py::test_activity_websocket_pings_when_idle_and_refreshes_on_its_own_cadence` (`_real_app()`, patched `session`, `config.web_oauth_redirect_uri`, `resolve_membership`). Patch `bot.web.api._presence_allowed` for socket-flow tests and test `_presence_allowed` directly with a mocked `bot_app` for the rules. Reset `sheet_presence` around each test.
  - `test_presence_frame_updates_tally_and_publishes`: `_presence_allowed` → `{10: 7}`; send `{"type":"presence","channels":["10"]}`; poll (≤2 s) until `sheet_presence.count(10) == 1`; `events.publish` (patched) called with `{"type":"presence","guild_id":7,"channel_id":"10","presence_count":1}`.
  - `test_closing_the_socket_drops_its_claims`: as above, then exit the `async with`; poll until `count(10) == 0`; a publish with `presence_count: 0` happened.
  - `test_malformed_frames_do_not_close_the_socket`: send `"not json"`, `{"type":"presence","channels":"10"}`, `{"type":"other"}`; then with `_WS_PING_SECONDS` patched to 0.02, still receive `{"type":"ping"}`.
  - `test_presence_allowed_rules` (direct, no socket): with a fake bot where channel 10 (guild 7) is a puzzle channel the member can view, channel 11 is visible but has no puzzle row (general channel), channel 12 is a puzzle in guild 8 (not in membership), channel 13 is a puzzle the member cannot view: `_presence_allowed(["10","11","12","13","x",5,"10"], 1, {7}) == {10: 7}`; `_presence_allowed("10", 1, {7}) == {}`; with 25 valid-looking ids only the first 20 are looked up (assert on `get_channel` call count == 20).
  - `test_presence_events_use_channel_visibility`: `_ws_event_visible({"type":"presence","guild_id":7,"channel_id":"10","presence_count":1}, ...)` delegates to `_activity_event_visible` (patched AsyncMock returning False → False; True → True).
  - `test_refresh_revalidates_claims`: `_presence_allowed` returns `{10: 7}` first, then `{}`; with `_WS_AUTH_REFRESH_SECONDS` patched to 0.05, after the refresh `count(10) == 0`.

- [ ] **Step 2: Run to verify failure.**

- [ ] **Step 3: Implement in `ws_activity`:**
  - A per-connection key `conn = object()`; keep `last_raw` (the last raw `channels` value received).
  - Start a reader task after sending `ready`: loop `await websocket.receive()`, `json.loads` in try/except, on a `presence` frame set `last_raw`, call `_presence_allowed(raw, user["id"], membership)` (read the *current* `membership` variable via a small mutable holder or closure over a dict), then `set_channels(conn, user_id, allowed)` and `events.publish(sheet_presence.event_for(c))` for each changed channel. Any exception in one frame is logged and the loop continues; a disconnect ends the task quietly.
  - On each membership refresh in the main loop: if `last_raw` is not None, re-run the same validate-set-publish step.
  - In `finally`: cancel and await the reader task (suppress `CancelledError`), then `drop(conn)` and publish an event for each changed channel. Keep the existing `events.unsubscribe(queue)`.
  - Add `"presence"` to the `("message", "message_edit", "message_delete", "voice")` tuple in `_ws_event_visible`, with a one-line comment that `presence` carries the puzzle's text channel id.

- [ ] **Step 4: Run to verify pass**, plus the existing socket tests: `tests/test_sheet_presence_ws.py tests/test_web_hardening_lows.py tests/test_ws_activity_visibility.py tests/test_ws_ticket.py tests/test_voice_web.py`.

- [ ] **Step 5: Commit** — `feat(presence): activity socket accepts presence frames from the extension`

---

### Task 3: Board payload carries `presence_count`

**Files:**
- Modify: `bot/web/data.py` (puzzle JSON builder, next to `**voice_fields(...)` ~line 549)
- Test: `tests/test_voice_web.py` style — add to new `tests/test_sheet_presence_board.py`

**Interfaces:**
- Produces: every puzzle dict in `data.get_hunt_puzzles(...)` has `"presence_count": int` = `sheet_presence.count(int(channel_id))`, or `0` when the puzzle has no channel. No hunt-level field.

- [ ] **Step 1: Failing test** `test_board_puzzles_carry_presence_count`: using `_Dispatcher`/`_row` from `tests/test_hunt_puzzles_payload` (as `tests/test_voice_web.py::_board` does) with two rows `channel_id=500` and `channel_id=None`, patch `bot.web.data.sheet_presence.count` with `{500: 2}` → first has `presence_count == 2`, second `0`. Check `_row` supports `channel_id`; if it uses a different key, follow `_row`.
- [ ] **Step 2: Run, fails (KeyError).**
- [ ] **Step 3: Implement** — import `sheet_presence` in `bot/web/data.py`; add the field.
- [ ] **Step 4: Run, passes**, plus `tests/test_voice_web.py tests/test_hunt_puzzles_payload.py`.
- [ ] **Step 5: Run** `pipenv run basedpyright bot/` → 0 errors. **Commit** — `feat(presence): board payload carries presence_count`

---

### Task 4: Dashboard badge

**Files:**
- Create: `frontend/src/lib/presence.ts`, `frontend/src/hooks/usePresenceFeed.ts`, `frontend/src/components/PresenceBadge.tsx`
- Modify: `frontend/src/types.ts` (puzzle type gets `presence_count: number`; `ActivityEvent` gets `presence_count?: number // for type === "presence"; channel_id is the TEXT channel`), `frontend/src/pages/HuntBoard.tsx` (call the hook beside `useVoiceFeed()` ~line 229 and pass `presence` wherever `voice={voice}` goes to `PuzzleTable` / `BoardGroup`), `frontend/src/components/PuzzleTable.tsx` (~line 256), `frontend/src/components/BoardGroup.tsx` (~lines 154, 183, 210), any test fixture puzzles that must now include `presence_count: 0` (e.g. `LazyOverlays.test.tsx`).
- Test: `frontend/src/lib/presence.test.ts`, `frontend/src/components/PresenceBadge.test.tsx`

**Interfaces:**
- Produces:
  - `type LivePresence = Record<string, number>`; `emptyPresence: LivePresence = {}`.
  - `applyPresenceEvent(state: LivePresence, ev: ActivityEvent): LivePresence` — only `type === "presence"` with a `channel_id` and numeric `presence_count`; otherwise returns `state` unchanged (same object).
  - `puzzlePresenceCount(p: { channel_id: string | null; presence_count: number }, live: LivePresence): number` — live value wins once present, else payload, else 0.
  - `usePresenceFeed(): LivePresence` — mirrors `frontend/src/hooks/useVoiceFeed.ts`.
  - `PresenceBadge({ count }: { count: number })` — memo; `null` when `count <= 0`; Mantine `Badge` like `VoiceBadge` with `IconUser` (size 12), the number as its text, `data-tip` and `aria-label` = `` `${count} ${count === 1 ? "person" : "people"} on this puzzle (Puzzle Chat users)` ``.

- [ ] **Step 1: Failing tests:**
  - `presence.test.ts`: applying `{type:"presence",channel_id:"10",presence_count:2}` to `{}` gives `{"10":2}`; a `voice` event returns the same object; `puzzlePresenceCount({channel_id:"10",presence_count:1}, {"10":3}) === 3`; with `{}` → `1`; with `channel_id: null` → payload; a live `0` wins over payload `2` (→ 0).
  - `PresenceBadge.test.tsx` (same `wrap` helper as `PuzzleVoice.test.tsx`): count 1 → contains `1 person on this puzzle (Puzzle Chat users)` and `>1<`; count 3 → `3 people on this puzzle`; count 0 → `""`.
- [ ] **Step 2: Run, fail.**
- [ ] **Step 3: Implement** the lib, hook and badge; place `<PresenceBadge count={puzzlePresenceCount(p, presence)} />` immediately after each `<VoiceBadge …/>` on puzzle rows (not on the hunt header). Presence must not join `voiceRowBg` (no row tint).
- [ ] **Step 4: Run** `cd frontend && timeout 300 npx vitest run > /tmp/fe.log 2>&1` (whole suite: fixture types changed) and `timeout 300 npm run build > /tmp/fe-build.log 2>&1` (tsc). Both pass.
- [ ] **Step 5: Commit** — `feat(presence): dashboard shows a live presence badge on puzzle rows`

---

### Task 5: Extension reports its front-tab puzzles

**Files:**
- Create: `extension/src/lib/presence.js`
- Modify: `extension/src/background.js` (socket `ws.onopen` ~line 1906; tab listeners ~lines 1140–1185; `persist` ~line 174)
- Test: `extension/test/presence.test.js`

**Interfaces:**
- Produces (in `extension/src/lib/presence.js`):
  - `countsForPresence(entry) -> boolean` — true only when `entry` exists, `entry.id != null`, `entry.channel_id` is set, `!entry.drawer`, and `entry.hunt_sheet !== true`. (Board entries from `lookupHunt` have no `id`; drawer entries carry `drawer`; puzzle pages carry `page: true` **and count**.)
  - `presenceChannels(activeTabIds: number[], registry) -> string[]` — sorted, unique `String(channel_id)` of active tabs whose `registry.get(tabId)` passes `countsForPresence`.
  - `createPresenceSender({ send, delayMs = 1000, setTimer = setTimeout, clearTimer = clearTimeout })` returning:
    - `update(channels: string[])` — trailing debounce of `delayMs`; when it fires, calls `send({ type: "presence", channels })` only if `channels` differs from the last sent set.
    - `connected(channels: string[])` — cancels any pending timer and sends immediately, unconditionally (new socket: the server knows nothing).
- In `background.js`:
  - `const presence = createPresenceSender({ send: (msg) => { if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg)); } })`.
  - `async function currentPresence()` → `chrome.tabs.query({ active: true })` ids → `presenceChannels(ids, registry)` (await `ready` first).
  - `schedulePresence = () => currentPresence().then((c) => presence.update(c)).catch(() => {})`. Call it from `persist` (every registry change already persists) and from `tabs.onActivated`, `tabs.onRemoved`, `tabs.onAttached`, `tabs.onDetached`, `windows.onRemoved`.
  - In `ws.onopen`: `currentPresence().then((c) => presence.connected(c))`.

- [ ] **Step 1: Failing tests** in `extension/test/presence.test.js`:
  - `countsForPresence`: puzzle sheet entry `{id:1, channel_id:"10"}` → true; page `{id:1, channel_id:"10", page:true}` → true; drawer `{id:1, channel_id:"10", drawer:1}` → false; board `{channel_id:"99"}` (no id) → false; hunt sheet `{channel_id:"99", hunt_sheet:true}` → false; `undefined` → false.
  - `presenceChannels`: tabs 1 and 2 both active, both entries for channel `"10"`, tab 3 active on channel `"11"`, tab 4 inactive on `"12"` → `["10","11"]` (one entry per puzzle — the "two windows on one puzzle" case).
  - Sender (fake timers): `update(["10"])` twice within the delay → one `send`; after the delay `send` called with `{type:"presence",channels:["10"]}`; another `update(["10"])` → no further send; `update([])` → sends `[]`; `connected(["10"])` after sending `["10"]` → sends again immediately (Review Focus 4).
- [ ] **Step 2: Run, fail.**
- [ ] **Step 3: Implement** `presence.js` and the `background.js` wiring.
- [ ] **Step 4: Run** `cd extension && timeout 300 npx vitest run > /tmp/ext.log 2>&1` — whole suite; check the **skipped count did not move** (a broken `chrome` stub shows as skips, not failures).
- [ ] **Step 5: Commit** — `feat(extension): report front-tab puzzles for the presence count`. Do **not** bump the extension version here; the version bump belongs to the next store release.

---

### Task 6: User guide

**Files:**
- Modify: `docs/user-guide.md` (icon table, after the Headphones row ~line 205)

- [ ] **Step 1:** Add the row: `| Person | How many teammates have this puzzle's sheet or puzzle page in front right now (hover for the number). Counts only people using Puzzle Chat. |`
- [ ] **Step 2:** Build-check the guide: from `frontend/`, `timeout 120 node build-guide.mjs > /tmp/guide.log 2>&1` → exits 0 (needs `node_modules`, see Global Constraints). Screenshots are regenerated by `ops/guide-screenshots` later, not here.
- [ ] **Step 3: Commit** — `docs(guide): presence badge on puzzle rows`

---

## Hand-test script (to go in `docs/PLANS.md` under this item when built)

Setup: test site (puzzbot.com) with server tasks deployed; the unpacked extension built from this branch loaded into the fixed test folder on stetson; a hunt with puzzles A and B; two Discord accounts (Alice in Chrome profile 1, Bob in profile 2), both with Puzzle Chat logged in; a third browser showing the hunt board.

1. Alice opens A's sheet → within ~2 s A's row shows 👤 1. Hover: "1 person on this puzzle (Puzzle Chat users)". No names anywhere.
2. Alice opens B's sheet as a new tab in the same window → A shows nothing, B shows 👤 1.
3. Alice drags A's tab into a new window → A 👤 1 and B 👤 1.
4. Alice also opens A in front in the second window and in a third window → A still 👤 1.
5. Bob opens A → A 👤 2.
6. Alice opens the board with A's drawer open in front of every window → she counts nowhere; A 👤 1 (Bob).
7. Alice closes Chrome → within seconds her counts drop; A 👤 1 (Bob).
8. Restart the test bot (`systemctl --user restart puzzbot`) → after the extension reconnects, Bob's 👤 1 on A returns without Bob touching anything.
9. Board refetch check: with the board open, flick between tabs for 30 s → no board reload (network tab shows no `/board` refetch for presence).
10. Leave the board open on a third browser; Alice opens A (👤 1); restart the test bot; while it is down Alice closes A's tab; once the bot is back, within about 30 s the board shows no badge on A (no ghost count).

Run 2026-12-17 on fedora against test (unpacked build from staging 5fee25ce): all 10 checks passed.
