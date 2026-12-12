# Bot-made sheets announce themselves — design

Agreed with the user 2026-12-10 (short design: small change). Builds on
`2026-12-10-hunt-sheet-threads-design.md`.

## Intent

Whenever the bot makes an extra sheet — a puzzle's extra (`!add_sheet` in a puzzle channel
or the dashboard) or a hunt working sheet (`!add_sheet` elsewhere in the hunt or the
dashboard) — the channel it belongs to hears about it, with the link and who added it.
Today only the bang path replies, with no link, and the dashboard path posts nothing.

## Decisions (user)

- One shared announcement, posted by the service, so the bang and web paths cannot diverge.
- Only sheets the bot creates are announced. Solver tabs the files-mode poller registers
  stay quiet.
- The announcement replaces the bang's "✅ Added sheet…" reply (no double post).

## Approaches

- **Announce in the service (chosen).** `add_sheet` / `add_hunt_sheet` post it; both edges
  pass who added it. One message shape, one place.
- Announce at each edge — rejected: the user asked for shared and no divergence.

## Design

- `add_sheet(hunt, puzzle, name, *, added_by="")` and `add_hunt_sheet(hunt, name, *,
  added_by="")`. Bang passes `ctx.author.display_name`; web passes `_display_name(current_user())`.
- Message: `📄 **{added_by}** added sheet **{name}**: {url}`; with no `added_by`,
  `📄 Added sheet **{name}**: {url}`; the `: {url}` part is left out when there is no link.
  A hunt sheet with a thread appends ` · discuss in <#thread_id>`. Sent with no mentions
  allowed (names are user text).
- Where: a puzzle extra → `puzzle.channel_id` (a mini's thread for a mini); a hunt sheet →
  `hunt.channel_id`. Best-effort: a Discord failure is logged, never fails the add.
- Bang `!add_sheet`: the "✅ Added sheet…" replies go. A hunt sheet added from a channel
  other than the hunt's general channel replies only with a pointer to it, so the command
  is not silent there.

## Calls made by the builder

- The pointer reply for hunt sheets added elsewhere — otherwise `!add_sheet` in a group
  channel would appear to do nothing.
- Link for puzzle extras from `additional_sheet_location(hunt, sheet)`.
