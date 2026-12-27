# Plan: `!backsolve` and varied solve messages

Status: BUILT 2026-12-26 on branch `backsolve` (bot and dashboard; not merged, not pushed, not
hand-tested). What was built: `!backsolve` (`!bs`) and the solve window's Backsolved tick, both a
normal solve recorded with the `backsolved` status; two pools of lines in
`bot/core/solve_lines.py`, chosen for a full solve or backsolve only; the server's custom emoji
named `backsolved`, looked up by name, with a standard fallback; lines for particular people as
the top-level `solve_lines_by_user` key of config.json (nobody configured); the line carried on
the solve's board push and shown as a toast on every open dashboard of the hunt. Not built: the
extension using the line, and copying the emoji to new team servers. The open questions below
were answered by the user before the build; the answers are the first lines of this status.

## The idea (user's words, paraphrased)

1. A **`!backsolve`** command that solves a puzzle like `!solve`, but announces it with a sarky
   line picked at random from a pool, e.g. "Couldn't be bothered actually solving the puzzle?",
   using the server's own **backsolve custom emoji** in the message.
2. If the person backsolving is **Gizmo**, recognise that and say something like
   "Gizmo strikes again".
3. Bigger piece: **several solved messages** in general (a pool, not the one fixed
   "Great work!"), for ordinary solves too.
4. These messages should appear **on the dashboard's toasts as well as in Discord**.

## Where it fits today

- Solve announcements: `bot/core/notifier.py`
  - `build_solved_embed` (≈ line 580): the shared "PUZZLE SOLVED!" embed for the bang `!solve`,
    the dashboard solve (`web_post_solved_embed`) and the cog-unavailable fallback. The
    description is fixed: `"{emoji} :partying_face: Great work! Marked the solution as ..."`.
  - `_SOLUTION_UPDATE_WORDING` (≈ line 500): partial / change / add / added_open / answers wording.
  - Keep one seam: the varied lines should be chosen inside these builders (or a helper they
    call), so the bang and dashboard paths can't drift again (see the #79 note on the builder).
- `!solve`: `bot/cogs/puzzles.py` (`async def solve`, ≈ line 5184). `!backsolve` would be a sibling
  calling the same service solve, plus a "backsolved" flag for the message.
- Random-line precedent: `IPN_LINES` + `random.choice` in `bot/cogs/utility.py` (`!ipn`).
- Dashboard solve toasts: `frontend/src/lib/solveSend.ts` (`sendSolve`, progress toast
  "Solving …") and `frontend/src/lib/progressToast.ts` (`trackInToast`).
- Who solved it: `puzzles.solved_by` (migration 063) is already recorded and shown in the embed.

## Decisions (user, 2026-12-08)

- **Recorded as a status.** A backsolve sets the existing `backsolved` status instead of `solved`
  (`STATUSES` in `bot/core/constants.py` already has it, and `puzzle_service` treats
  "solved"/"backsolved" as the same solved state, ≈ line 3799). Everything else is a normal solve:
  answers, counts, roll-ups, the sheet going green, the channel moving.
- **The dashboard gets it too** (bang/web parity): a backsolve option in the solve window.
- **The emoji goes to team servers through the template.** Fresh team servers are made from the
  server template, so put the backsolve emoji there. Open: whether a Discord server template
  carries custom emoji at all (it may not; then copy it at `!setup_server`, the pending
  custom-emoji-copy idea). Keep a standard-emoji fallback for a server without it.
- **Gizmo by Discord user id**, not display name.
- **Lines live in the code for now** (like `IPN_LINES`), not in settings.
- **Toasts for everyone.** The user asked whether a toast pushed to everyone's dashboard would be
  better than the extension's solve notification. Recommendation: both, not either, as they reach
  different people. The extension's notification is a desktop (OS) notification, opt-in in its
  Options ("Solves"), and it reaches people with no dashboard open. A dashboard toast reaches only
  those looking at a dashboard tab, and needs no extension. Send the same chosen line to both:
  carry it on the solve's board event (already pushed to every open dashboard, so no new requests),
  toast it there, and let the extension use it as its notification text. To avoid doubles, the
  extension could skip its desktop notification when a dashboard tab of that hunt is the active
  tab. Confirm with the user when this starts.

## Open questions (some answered above, see Decisions)

- **Backsolve: just a message, or recorded?** Is a backsolve a different kind of solve (stored
  flag, shown on the board/roll-up, counted in stats), or the same solve with different wording?
- **Answer shape:** does `!backsolve ANSWER` behave exactly like `!solve` (multi-answer, counts,
  partials, the cut-short prompt), or only for a single full answer?
- **Dashboard equivalent:** project principle is bang/web parity. Should the dashboard solve
  window get a "Backsolved" tick or button?
- **The emoji:** which server(s) have it, and what is it called? Custom emoji are per guild. Team
  servers are created fresh per hunt (multi-server design), so it would need copying there (the
  pending custom-emoji-copy idea) or a fallback (a standard emoji) when the server lacks it.
- **Recognising Gizmo:** by Discord user id (stable), not display name. One hard-coded user, or a
  general "per-person lines" table (user id → extra lines) an admin can edit? Where does the
  dashboard solver's identity come from: the logged-in Discord account, so the same id works.
- **Which toasts:** only the solver's own toast (the "Solving …" toast turning into the line), or
  a toast for everyone watching the board when anyone solves (board push events)? The second is
  bigger, and teammates are US-based with several tabs open (see the board-refetch saturation
  note): it would ride the existing board events, not new requests.
- **The pool:** who writes the lines and where do they live: in code (like `IPN_LINES`), or
  editable per server/hunt in settings? Separate pools for solve, partial, backsolve, solved by
  a specific person?
- **Tone limits:** anything that must stay plain (e.g. the hub's finishers channel or another
  team's view)?

## Rough phases (once the facts are settled)

1. **Message pools in one seam.** A small module of line pools plus a chooser
   (kind: solve / partial / backsolve, plus an optional per-person line), used by
   `build_solved_embed` and `_SOLUTION_UPDATE_WORDING`. The test seeds `random`, or the chooser
   takes the picker, so tests stay deterministic.
2. **`!backsolve`.** The command, the parity path on the dashboard if wanted, and the backsolve
   emoji with its fallback. Record the flag if that's decided.
3. **Per-person lines** (Gizmo), keyed by Discord user id.
4. **Toasts.** The solve endpoint returns the chosen line; the dashboard's solve toast shows it.
   If everyone should see it, carry it on the board event.

## Not decided / not to assume

- No new migration until "is a backsolve recorded" is answered.
- Don't hard-code Gizmo's id in code without checking where the user wants it configured.
