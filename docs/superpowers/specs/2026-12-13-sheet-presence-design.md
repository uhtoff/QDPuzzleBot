# Sheet presence: who is on each puzzle — design

Date: 2026-12-13. Status: draft for approval.

> **Superseded in part (2026-12-22):** an open puzzle drawer on the dashboard now counts — see `2026-12-22-dashboard-presence-design.md`.

## Why

During a hunt, teammates want to know who is working where, so they can go straight to them.
The Puzzle Chat extension already knows which puzzle each sheet tab belongs to; Google exposes
no "who has this sheet open" API, so the extension is the only practical source.

## How this works in real life

- Several teammates per hunt, many working at once, mostly US-based against a Manchester server.
- A typical solver keeps many puzzle sheets open as tabs in one window and looks at one at a
  time. Some use two windows side by side, or two computers.
- Not everyone has the extension, or the latest version. Counts are therefore a lower bound.
- A wrong count costs little: someone walks over to a puzzle nobody is on, or misses one person.
  Showing a hunt's presence to someone who cannot see that hunt would be the real mistake.

## Goals

- Each puzzle on the hunt board shows how many people have it in front right now ("👤 2").
- The server knows *who* (Discord user ids) so names can be shown later with a dashboard-only change.

## Non-goals (for now, decided 2026-12-13)

- **No names anywhere.** The board shows the count only. Names are not sent to browsers at all
  (left unshown in the payload they would still be readable in dev tools).
- Nothing in the extension's own panel ("Also here: …").
- No buttons on the badge (no join-voice, no DM). Visible only.
- No idle drop-off. A person left on a tab while at lunch still counts.
- No persistence, no history, no sparkline. Presence is in memory only.

## Anti-goals

- Polling traffic from every browser all hunt (cf. the board-refetch saturation of 2026-12-04).
- A presence change triggering a board refetch. It must be applied in place, like voice.
- Leaking a hidden hunt's activity to someone outside its team role.

## What counts as "on a puzzle" (examples agreed in conversation)

Rule: a person is on puzzle P if, in any window of any of their browsers, the **front tab** is
a tab the extension has matched to P (a sheet tab, or a puzzle page the extension links to P).

1. Alice has 15 sheet tabs in one window, looking at A → she counts on A only. Switching to B's
   tab moves her to B.
2. Alice has A in front in one window and B in front in another → she counts on both.
3. Alice has A on her laptop and B on her desktop → she counts on both.
4. Alice leaves A in front and goes to lunch → she still counts on A until the tab changes, the
   tab closes, or her browser disconnects (sleep, closed laptop, network). Accepted.
5. Alice has A in front in two windows, or on two computers → A counts her **once** (distinct users).

6. Alice is reading P's page on the hunt website, which the extension has matched to P → she
   counts on P. Reading the puzzle is working on it (confirmed 2026-12-13).
7. Alice has the dashboard board in front with P's drawer open → she counts **nowhere**.
8. Alice has the bare board, or the hunt's own spreadsheet, in front → she counts **nowhere**.
   There is no hunt-level presence badge (confirmed 2026-12-13).

So only two kinds of registry entry count: a puzzle's sheet, and a puzzle page matched to it.
The extension's registry also holds board tabs (`lookupHunt`, general channel), drawer tabs
(`lookupDrawer`, `drawer: id`) and the hunt spreadsheet (`hunt_sheet: true`); these are filtered
out **in the extension** and never sent.

## Approaches considered

1. **Report over the extension's existing websocket (chosen).** On any change to the set of
   front-tab puzzles, the extension sends its full current set. The server tallies in memory;
   closing the socket removes that connection's claims at once; after a server restart each
   extension resends on reconnect. Exact, nothing stale, no new polling. Cost: the socket, today
   send-only from the server, must also be read.
2. HTTP heartbeat every 30–60 s with server-side expiry. Simpler server, but counts lag by up to
   two minutes and every browser polls all hunt. Rejected on the load anti-goal.
3. A script inside the Sheets page reporting visibility. Duplicates the extension's tab tracking
   and runs inside a heavy page. Rejected.

## Design

### Extension (`extension/src/background.js`)

- Compute the **presence set**: for each window, its active tab; keep those whose `registry`
  entry is a puzzle sheet or a matched puzzle page (not board, drawer or hunt-sheet entries —
  see examples 7–8); collect their `channel_id`s (strings).
- Recompute and send when any of these may change it: `tabs.onActivated`, `tabs.onRemoved`,
  `tabs.onAttached`/`onDetached`, `windows.onRemoved`, a `registry.set`/`delete` for a tab that is
  active, and on `ws.onopen` (always send, even if empty, so a restarted server learns it).
- Send only when the set differs from the last sent set on this socket, coalesced (e.g. 1 s
  trailing debounce) so fast tab-flicking sends one message.
- Message: `{"type": "presence", "channels": ["<channel_id>", …]}`. Full set, never a delta.
- No new permissions.

### Server

- New in-memory module alongside `bot/core/voice_presence.py`, e.g. `bot/core/sheet_presence.py`:
  `connection_id -> (user_id, set[channel_id])`, with a derived per-channel count of **distinct**
  users. Functions to set a connection's set (returning channels whose count changed), drop a
  connection, and read a count.
- `bot/web/api.py` `ws_activity`: run a receive loop concurrently with the existing send loop.
  On a `presence` message: drop any channel id that is not a live puzzle's channel (a hunt
  general channel is ignored too, as a second guard on examples 7–8) or that the user may not see
  (same per-hunt visibility as `voice` events — `_activity_event_visible`-style check), cap the
  list (e.g. 20), then update the tally. In `finally`, drop the connection. Ignore other inbound
  types. Dashboard SPA sockets never send, so they are unaffected.
- On a count change, publish `{"type": "presence", "guild_id", "channel_id", "presence_count"}`
  through `bot/web/events.py`. Add `"presence"` to the `voice` branch of `_ws_event_visible`.
- Board payload (`bot/web/data.py`): each puzzle gains `presence_count`, read from the module,
  next to `voice_count`, so a fresh board load is right without waiting for events.
- Re-validate visibility when membership refreshes (every `_WS_AUTH_REFRESH_SECONDS`): if the
  user lost access, their claims on now-hidden channels are dropped.

### Dashboard (`frontend/src`)

- Mirror `lib/voice.ts`: a reducer applying `presence` events by `channel_id`, falling back to
  the board's `presence_count`.
- A `PresenceBadge` ("👤 n", hidden at 0) beside each `VoiceBadge` on puzzle rows
  (`PuzzleTable.tsx`, `BoardGroup.tsx`). No tooltip with names. Title text: "n people on this
  puzzle (Puzzle Chat users)".

### Release

- Server + dashboard ship first (harmless without senders). Extension change ships in the next
  extension release (minor version bump; no new permissions, so no new install warning).
- User guide: a line on the badge and that it counts Puzzle Chat users only.

## Constraints

- No migration. No schema change.
- Presence must never cause a board refetch.
- Follow the existing websocket default-deny visibility rule.

## Left to the builder

- Exact debounce value, cap, and module/function names.
- Whether a minimised window's front tab counts (simplest: yes).
- How the receive loop and send loop share the socket in Quart (a task per direction, cancelled
  together).
