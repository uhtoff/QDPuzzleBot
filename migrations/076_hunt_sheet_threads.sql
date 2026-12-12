-- 076_hunt_sheet_threads.sql
-- A hunt-level working sheet gets a discussion thread off the hunt's general channel
-- (user, 2026-12-10).
--   additional_sheets.thread_id   the thread's Discord id; NULL for puzzle extras and
--                                 for hunt sheets made before this. Removing the sheet
--                                 archives the thread.
--
-- PRE-FLIGHT: none needed. Additive nullable column, NULL is right for every existing
-- row. The dataclass gains thread_id in the same commit and the generic commit writes
-- every field, so this must apply before the new code runs -- deploy.sh migrates
-- before the restart.
--
-- Plain ADD COLUMN (no IF NOT EXISTS: MariaDB-only, CI's MySQL 8 rejects it).
ALTER TABLE `additional_sheets`
  ADD COLUMN `thread_id` BIGINT UNSIGNED NULL DEFAULT NULL;
