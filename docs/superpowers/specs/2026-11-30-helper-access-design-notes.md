# Helper access (root panel, spoiler-free board) — decisions so far

Date: 2026-11-30 · Status: notes, NOT a full design. Comes after load monitoring
(`2026-11-30-load-monitoring-design.md`). Brainstorm the gaps before planning.

## Why

Let people with standing to fix things — but who are not on a hunt's team — help with that hunt from
the dashboard without being spoiled. Today an active hunt is visible only to holders of its team role,
mods included (decided 2026-06-21), so a non-playing mod cannot see it at all.

## Helpers

- **Root** (bot operator, Russ / Discord account Uhtoff; config `web.root_user_ids`): every hunt on
  every server.
- **Hub mods**: team-server hunts belonging to their hub's multi-team hunts.
- **Server mods without the team role**: hunts on their own server (single-server hunts).

## What a helper gets

- **Hunt settings**: always (not secret). Changes by a non-team helper are posted to the hunt's
  admin channel and access-logged.
- **Spoiler-free board**: only when the hunt's team has switched on "let non-team helpers see a
  spoiler-free board" (per hunt, default off). One switch covers all helper kinds.
  - The switch is **team-only**: changeable only by someone holding the hunt's team role with admin
    standing. Helpers see it read-only in settings. Changes are posted to the admin channel.
  - Shows structure, puzzle names, solved/unsolved, activity. Withholds answers (chips, Matching,
    roll-ups, placements, Feeds columns), sheet links, relayed chat, all extension features.
    Enforced server-side via a separate redacted endpoint — withheld fields are never sent.

## UI

- A separate **Helping** page (menu item only when the user has something to help with); the main
  hunt list is unchanged.
- Rows: hunt, server, board shared/private, [Settings], [Board] (only if shared).
- Root additionally sees the server list + Load section (built in the monitoring project).

## Open

- Exact admin-standing test for "team-only" switch on a team server vs a hub.
- Does a server mod with the team role ever use the Helping view? (Probably not — they have the board.)
- Archived hunts: already visible to guild members; helpers from elsewhere?
