# Staging review of Helping, Change role and new hunt defaults

Reviewed 27 December 2026, covering the 15 commits in `20c2c6ad..136e5a1d`.
I would hold release for findings 1 and 2.

## 1. High — Join can grant admin access to solvers

Team-server setup pins `mod` as the dashboard admin role. Change role offers
every unmanaged role except @everyone, including `mod`. If an operator picks
it, the lobby's Join button gives ordinary roster members that admin role.

Exclude privileged roles from the picker and enforce the restriction in the
service so it covers Manage, Helping and `!set_hunt_role`. Check that an
ordinary roster member can still join with a team role and gets no admin role.

[Role choices and validation](../../bot/core/puzzle_service.py#L9735) ·
[Server setup](../../bot/core/server_setup.py#L193) ·
[Lobby Join](../../bot/core/role_panel.py#L81)

## 2. High — A successful retry can leave the old team reading puzzle channels

1. Change the role from Wrong to Right. The service saves Right before editing Discord.
2. The category edit succeeds and one channel edit fails. The channel still explicitly allows Wrong.
3. Pick Right again. The saved role already matches, so `old_role` is now `None`.
   The channel differs from its category, so the merge preserves Wrong and adds Right.
   The retry can report success while both teams can read the channel.

Retain enough information to revoke the previous role on failed channels
when retrying. The existing repair test starts with an empty channel. Add
the sequence above and check that Wrong loses access while unrelated manual
permissions survive.

[Role save and channel edits](../../bot/core/puzzle_service.py#L9767) ·
[Retry test](../../tests/test_regate_hunt.py#L243)

## 3. Medium — Helping reports archived hunts as gated despite broader access

Helping allows a role change on an archived hunt and reports that it is now
gated. The dashboard lets every server member read archived hunts. Discord's
archive flow also detaches the surviving general channel from the categories
that Change role updates.

Decide whether to refuse role changes while archived or describe them as
setting the role for unarchiving. Verify the result for a server member
outside the selected role.

[Helping role route](../../bot/web/helping.py#L104) ·
[Dashboard visibility](../../bot/web/auth.py#L379) ·
[Discord archive](../../bot/core/puzzle_service.py#L10520)

## 4. Low — Team-server setup still defaults to files

A request to `POST /api/guilds/<guild_id>/setup` that omits `sheet_mode`
passes `files` to setup. The dashboard supplies its own default explicitly,
so this affects callers relying on the API default. Use `DEFAULT_SHEET_MODE`
and update the route test that still expects `files`. Keep explicit mode choices working.

[Setup route](../../bot/web/actions.py#L3609) ·
[Route test](../../tests/test_setup_web.py#L377)

## Verification

Read the source, test cases and [recorded hand tests](../hand-tests/2026-12-26-helping-page.md).
`git diff --check HEAD~15 HEAD` passed. The findings come from code inspection.
No tests, basedpyright, live Discord or Drive checks were run for this review.

## Outcome (27 December 2026)

All four findings were confirmed and fixed.

1. Admin roles are refused as the team role on team-server hunts only; other servers have no Join.
2. Roles a hunt has left are stored (`hunts.leaving_role_ids`, migration 094) until a change reaches every channel.
3. An archived hunt's role can't be changed, from Helping, Manage or `!set_hunt_role`.
4. The setup route uses `DEFAULT_SHEET_MODE` (`11aa2475`).
