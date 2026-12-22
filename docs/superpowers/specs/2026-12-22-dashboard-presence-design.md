# Presence from the dashboard: an open puzzle drawer counts

Date: 2026-12-22. Status: approved by the user in conversation.
Supersedes one decision of `2026-12-13-sheet-presence-design.md` ("board, drawer and
hunt-spreadsheet tabs count nowhere"): the **puzzle drawer now counts**. The board itself and
the hunt spreadsheet still do not.

## How this works in real life

- Teammates want to see who is working where. Some work in the dashboard without the Puzzle
  Chat extension (e.g. building a jigsaw in mark-up from a puzzle's drawer).
- Everyone already sees the 👤 counts; only extension users were counted (user, 2026-12-22).

## Rule

A person counts on a puzzle while, in a dashboard tab that is the **front tab of its window**
(`document.visibilityState === "visible"`), either:
- that puzzle's **drawer is open**, or
- the **mark-up editor is open on one of that puzzle's pictures** (opened from its picture
  strip — which is inside its drawer, so this is normally the same puzzle).

Examples (user, 2026-12-22):
- Plum Meta's drawer is open on the board → Plum Meta counts you (👤 1), extension or not.
- You leave Plum Meta's drawer open and switch to your Discord tab → you no longer count on
  Plum Meta (matches the extension's front-tab rule).
- You have the extension, Plum Meta's sheet in front in one window and its drawer in front in
  another → still one count (the server counts a person once per puzzle across connections).
- Mark-up opened from the hunt board or the Evidence view (no puzzle) → counts nowhere.

## How

The dashboard's shared `/api/ws/activity` connection sends the same frame the extension
sends: `{"type": "presence", "channels": ["<puzzle text channel id>", ...]}`. The server
already validates (membership, channel visibility, max 20) and tallies per connection, one
count per user per puzzle. The dashboard:
- sends its current claim whenever it changes (drawer opens/closes/switches puzzle, mark-up
  opens/closes, the tab becomes visible/hidden);
- sends `[]` when hidden or when nothing is open;
- re-sends its current claim after the socket reconnects (a new connection starts empty);
- a puzzle with no text channel claims nothing.

No server, extension or schema change.

## Tests

- Unit: the pure function that turns (visible, drawer puzzle, mark-up puzzle) into the channel
  list — visible+drawer → [its channel]; hidden → []; no channel → []; drawer A and mark-up of
  A → [A] once.
- Browser (fake API records sent frames): opening a drawer sends that channel; closing sends
  []; switching the page to hidden (emulated `visibilitychange`) sends []; a reconnect re-sends.
- Server: none new (frames from a dashboard connection are already accepted); optionally one
  test that a non-extension-origin connection's presence frame is tallied.
