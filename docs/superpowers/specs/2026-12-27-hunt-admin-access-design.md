# Hunt admin: open to server and hub admins

Date: 2026-12-27 · Status: built 2026-12-27, at the user's request.
Changes who reaches the page of `2026-12-26-root-helping-page-design.md`; what the page does is unchanged.

## The rule (user, 2026-12-27)

"Show everything for root and otherwise show hunts for those who are admins on the hunt server or its hub."

- An admin is a holder of the Admin tier on that server. An organiser is not.
- A hunt's hub is the server holding its hub role (`hunts.roster_role_id`). A hunt with no hub role, or
  whose hub role has been deleted, has no hub here: only its own server's admins reach it.

## Examples

- Ann is an admin on Alpha. She sees every hunt on Alpha, including one gated to a team she isn't on.
- Bob is an admin on the hub but not a member of team server Beta. He sees Beta's hunt.
- Cat is an admin on Beta only. She sees Beta's hunt, not the hub's own hunts or other team servers'.

## What follows from it

- An admin now sees the name, team role and puzzle count of hunts they aren't on the team of, and can
  change the role, archive or delete them. Still no puzzle names, answers, sheets, board or chat:
  `hunt_visible` is unchanged.
- Whoever makes a change is not added to the team, and it is posted to that server's bot channel.
- The server checks every request, not only the list. A hunt you may not administer answers as one that
  doesn't exist.
- Archiving a team hunt to its hub still needs you to be an admin on the hub.
- The page moved from `/root/hunts` to `/admin/hunts` (API `/api/admin/hunts`): it isn't root's any more.

## Approaches

1. **One check, used by the list and by every per-hunt route (chosen).**
2. Open the Manage routes to admins off the team. They return puzzle names and share `hunt_visible`.
