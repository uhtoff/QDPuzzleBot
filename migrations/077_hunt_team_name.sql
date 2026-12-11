-- 077_hunt_team_name.sql
-- Team name on a hunt (docs/superpowers/specs/2026-12-10-hunt-team-name-design.md,
-- plan docs/superpowers/plans/2026-12-11-hunt-team-name.md).
--
-- hunts.team_name -- the confirmed name of the team playing this hunt: shown on the
-- dashboard and in the hunt pin, and used for the archived channel's name. Set at
-- setup (suggested from the server's last named hunt, or the hub role's name on a
-- team server) and editable afterwards; NULL means "not set" and the dashboard and
-- pin then show nothing. VARCHAR(150) like hunts.name.
--
-- PRE-FLIGHT: none needed. The column is additive and NULL-defaulted, and NULL is
-- right for every existing row by construction: no team name was recorded before
-- this migration, and NULL is exactly "not set". Nothing reads it except the code
-- that ships alongside.
--
-- Re-runnable only in the sense that a second apply fails loudly on the duplicate
-- column.

ALTER TABLE `hunts`
  ADD COLUMN `team_name` VARCHAR(150) NULL DEFAULT NULL AFTER `roster_role_id`;
