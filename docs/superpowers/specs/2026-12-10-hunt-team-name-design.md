# Team name on a hunt — design (short)

Date: 2026-12-10. Status: approach approved (option 1). Revised the same day: guess once at setup and confirm it, team name in the pin, blank-name rule.

## How this works in real life

- Team servers are already named after their team, and the hub roster role carries the team's name.
- On the main server, a hunt's team isn't recorded anywhere. The label we work out today is the
  server name, or the gating role's name (e.g. "MIT Solvers") when the server has several hunts.
  Neither one is the team name. Admins have been telling teams apart by the hunt-site login username.
- The team we register as can differ from hunt to hunt, even on the main server.

## Intent

Give each hunt a **confirmed** team name and show it on the dashboard, in the hunt's main pin, and in
the archived channel's name. The main point is that hunts on the main server are labelled properly.

## The rule: guess once, at setup, then confirm

The name is suggested only once, while the hunt is being set up. Whatever is saved counts as
confirmed. After setup, nothing guesses a team name, apart from the two fallbacks listed below.

Where the suggestion comes from:
- **A team server's setup (`ServerSetup`):** the hub roster role's name.
- **A new hunt from the dashboard:** the team name of the most recent hunt on the same server.
- **Neither of those available** (e.g. the server's first hunt): no suggestion, so the box starts empty.

Examples:
- New hunt on the main server: the form suggests "Quarantined Decrypters" from the last hunt. You
  click Create, and that name is saved.
- New team server: setup suggests the hub role's name. You confirm it, and it's saved.
- `!create_hunt` in Discord has no dialog, so the suggestion is **saved as it is**. It then shows in
  the hunt pin, where a wrong name gets noticed and fixed with the bang command.

## Where it shows

- **The dashboard hunt list (`HuntList.tsx`) and the board header (`HuntBoard.tsx`):** the team name
  next to the hunt name. **When it's blank, nothing is shown.**
- **The main hunt pin** (the hunt-info lines next to the login, `bot/cogs/puzzles.py:4324`; `!hunt_info`
  shows the same lines): `Team: <name>`. **When it's blank, the line is left out.** The pin refreshes
  when the name changes.
- **The extension hunt picker / Team Servers page:** these show the team name when there is one. The
  picker keeps today's guess (`_team_labeller`, `bot/web/api.py:141`) **only** for hunts with no team
  name, because that guess is how it tells two hunts on one server apart.
- **Archive (`<YYYY-MM> <hunt> - <team>`):** uses the team name. When it's blank, it falls back to
  today's default (`resolve_team_name`, `bot/core/hunt_archive.py:61`): the gating role's name, then
  the invoker's display name (user, 2026-12-10).

## Setting it

On the new-hunt form and the team server setup. Admins can change it afterwards from the board's
**Manage tab**: a field in `AdminSettingsPanel`, next to the login, saved through
`update_hunt_settings`. It's admin-only (`can_administer`) like the rest of that panel, and it stays
editable on an archived hunt, though that doesn't rename the archived channel. There's also a bang
command, which keeps the dashboard and Discord in step. A blank or whitespace-only entry clears it to NULL.

## Non-goals

- Renaming an archived channel when the team name changes later. **The archive name is fixed once it
  has been created** (user, 2026-12-10).
- A team-name setting for the whole server, and renaming roles to the team names.
- Backfilling team names on existing hunts. They stay blank until someone sets one.
- Any check for duplicate team names. It's only a label.

## Approaches considered

1. **(chosen) A column on each hunt, confirmed at setup.** The name is accurate when the team changes
   between hunts, and there's one place to set it.
2. A default team name per server with an override on each hunt. That gives two places to set the
   name and needs a rule for which wins; the setup suggestion gives nearly the same saving.
3. Rename the gating roles. No code is needed, but main-server roles are named after hunts, and on
   team servers the role name has to match the hub roster role.

## Constraints

- Migration **077** (076 is the hunt-sheet threads work on staging). Add a nullable
  `VARCHAR(150)` with no default. This is purely additive, and NULL is correct for every existing
  row, because NULL means "not set". It's MySQL-8-safe, so no `IF NOT EXISTS`.
- **The pin change goes last.** A parallel session is changing the hunt pin code
  (`_refresh_hunt_pin`, the sheet list in the pin). Build the pin line after that work has landed on
  staging.

## Left to the builder

- The bang command's name and shape (suggested: `!set_team <name>`, with no argument to clear it).
- Exactly where the label sits in the hunt list row and board header (shown dimmed, after the name).
- The query used for "most recent hunt on this server" (by start_time, falling back to id).
