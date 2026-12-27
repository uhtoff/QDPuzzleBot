# Root "Helping" page: fix a team role, archive, delete

**Superseded in part 2026-12-27:** the page is now **Hunt admin** at `/admin/hunts`, and is no longer root
only. Who reaches which hunt: `2026-12-27-hunt-admin-access-design.md`. The rest still holds.

Date: 2026-12-26 · Status: approved and built 2026-12-26. A first slice of
`2026-11-30-helper-access-design-notes.md`, whose other parts stay unbuilt.

## How this works in real life

- A hunt is sometimes set up gated to the wrong team role. The role box takes an exact name; anything
  else silently makes a new role.
- Nothing on the dashboard or in Discord can change a role once set.
- The person fixing it (root: the bot operator) is often not on that hunt's team, and must not be
  spoiled or become a team member just by fixing it.
- The team role matters most; archiving and deleting are the only other things wanted (user, 2026-12-26).

## Approaches

1. **Root only; team role, archive, delete (chosen).** Small, covers the need.
2. Root only, all hunt settings. Every settings route would have to be opened to helpers.
3. The whole helper idea (hub and server mods, spoiler-free board). Much larger.

## Design

**Helping page**, in the menu for root users only. Every hunt on every server, archived ones included:
name, server, team role (or "none"), puzzle count, archived or not. No puzzle names, answers, sheet
links, board or chat.

**Change role.** Pick from a list of that server's roles (not `@everyone`, not bot-managed roles).
- A role with no members is refused: the hunt would be invisible to everyone.
- Root is **not** added to the role. Nobody is copied from the old role, and the old role is kept.
- The hunt's categories and spreadsheet sharing move to the new role. Permissions added to those
  categories by hand are replaced.
- A team-server hunt's lobby **Join** gives the new role from then on.

**Added 2026-12-27, from testing:** every channel is written as well as its category (a category edit
left `#general` visible to the whole server), and the current role can be picked again to repair
channels left behind.

**Added 2026-12-27, from review** (`docs/reviews/2026-12-27-helping-and-change-role-review.md`):
- On a team server, an admin role (the pinned dashboard admin role, or one with Discord's Administrator)
  can't be the team role: Join would make every solver an admin. Other servers may still use one.
- Roles a hunt has left are remembered (`hunts.leaving_role_ids`, migration 094) until a change
  reaches every channel, so picking the role again also shuts the old team out.
- An archived hunt's role can't be changed: unarchive it first. Manage and `!set_hunt_role` agree.

**Change role in Manage** (admins on the team) and `!set_hunt_role` on an already-gated hunt do the
same, except that the person doing it is added to the new role, as when first gating.

**Archive / unarchive / delete** do exactly what the Manage buttons do, with the same typed
confirmations. A team hunt archives to its hub, which still needs the user to be an admin on that hub.

**Record.** Every change made from Helping is posted to the server's bot channel and audit-logged.
A bot channel everyone can see is used too (2026-12-27); if the message can't be posted, the page says so.

**Constraint (from the helper notes).** These are separate root-only routes. `hunt_visible` does not
change, so root gains no board, chat or extension data. Responses carry no puzzle names (the normal
delete reply lists failed puzzles by name; this one gives a count).
