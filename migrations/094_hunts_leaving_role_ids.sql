-- hunts.leaving_role_ids -- the team roles a hunt has been moved away from but
--   which some channel may still let in: Discord refused an edit partway
--   through a role change. Comma-separated Discord role ids; NULL means nothing
--   is left to do. The next role change (picking the current role again counts)
--   takes these roles off every channel, then clears the column.
--
-- Written only by HuntJsonDb.set_leaving_role_ids / clear_leaving_role_ids.
--
-- NULL is right for every existing row: past changes were not recorded.
-- Additive: code that does not know the column keeps working.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'hunts'
--     AND column_name = 'leaving_role_ids';
-- POST-CHECK (after the deploy has finished): expect 0 until a role change
-- has failed partway.
--   SELECT COUNT(*) FROM hunts WHERE leaving_role_ids IS NOT NULL;

ALTER TABLE `hunts`
  ADD COLUMN `leaving_role_ids` TEXT NULL DEFAULT NULL;
