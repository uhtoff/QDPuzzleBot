# Team name on a hunt — design (short)

Date: 2026-12-10. Status: approved approach (option 1); design awaiting approval.

## How this works in real life

- Team servers are already named after their team, so there the server name is the team.
- On the main server, a hunt's team isn't recorded anywhere. The label we work out today is the
  server name, or the gating role's name (e.g. "MIT Solvers") when the server has several hunts.
  Neither one is the team name. Admins have been telling teams apart by the hunt-site login username.
- The team we register as can differ from hunt to hunt, even on the main server.

## Intent

Give each hunt a label saying which team it belongs to. The label should show on the dashboard, and
the team name should be used in the archived channel's name, mainly so that hunts on the main server
are labelled properly.

## Goals

- An optional `team_name` on each hunt.
- A single helper works out every team label: the `team_name` if set, otherwise today's guess.
  On the dashboard the guess is the server name, or the role name when the server has several hunts
  (`_team_labeller`, `bot/web/api.py:141`). When archiving, the guess is the gating role's name, then
  the invoker's display name (`resolve_team_name`, `bot/core/hunt_archive.py:61`).
- Shown next to the hunt name in the dashboard hunt list (`HuntList.tsx`) and the board header
  (`HuntBoard.tsx`). The extension's hunt picker and the Team Servers page use the same helper.
- Archiving uses the team name for `<team>` in `<YYYY-MM> <hunt> - <team>`.
- Set it in three places: the new-hunt form, hunt settings (`update_hunt_settings`), and a bang command
  (dashboard/Discord parity).
- The new-hunt form pre-fills the team name from the most recent hunt on the same server.

## Non-goals

- Renaming an archived channel when the team name changes later. **The archive name is fixed once it
  has been created** (user, 2026-12-10).
- A team-name setting for the whole server (option 2), and renaming roles to the team names (option 3).
- Any check for duplicate team names. It's only a label.
- Showing the team name to players in Discord (`!hunt_info` etc.): this wasn't asked for. It's for the
  builder to decide, and only if it costs a single line.

## Approaches considered

1. **(chosen) A column on each hunt with a fallback, plus pre-fill.** The name is accurate when the
   team changes between hunts, there's one place to set it, and existing hunts keep today's labels.
2. A default team name per server with an override on each hunt. That gives two places to set the
   name and needs a rule for which wins; the pre-fill gives nearly the same saving.
3. Rename the gating roles. No code is needed, but main-server roles are named after hunts, and on
   team servers the role name has to match the hub roster role.

## Constraints

- Migration **077** (076 is the hunt-sheet threads work on staging). Add a nullable
  `VARCHAR(150)` with no default. This is purely additive, and NULL is correct for every existing
  row, because NULL means "fall back". It's MySQL-8-safe, so no `IF NOT EXISTS`.
- A blank or whitespace-only entry is stored as NULL.

## Left to the builder

- The bang command's name and shape (e.g. `!set_team <name>`, with no argument to clear it).
- Exactly where the label sits in the hunt list row and board header (shown dimmed, after the name).
- The query used for the pre-fill ("most recent hunt on this server" by id or by start_time).
