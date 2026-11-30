-- 072_rename_no_meta.sql
-- Rename the two "feeds no meta" flags to the name the commands, service, route and
-- UI already use (review 2026-11-29, N1):
--   puzzles.no_meta          -> puzzles.feeds_nothing          (added in 070)
--   puzzle_answers.no_meta   -> puzzle_answers.feeds_nothing   (added in 064)
-- Type, default and data are unchanged (TINYINT(1) NOT NULL DEFAULT 0).
--
-- Plain RENAME COLUMN: supported by MySQL 8.0 (CI) and MariaDB >= 10.5 (live 10.11).
-- No IF EXISTS on columns (MariaDB-only; MySQL 8 rejects it).
--
-- NOT silently re-runnable, by design: each statement fails loudly if `no_meta` is
-- already gone. A failure part-way (first applied, second not) is recovered by running
-- the second statement by hand and recording the migration as applied.
-- Self-verifying: a wrong table or column name fails on apply, so no pre-flight needed.
--
-- Deploy: ships together with the code that reads `feeds_nothing`. migrate runs before
-- the restart, so the old bot process sees the new column names for a few seconds.
ALTER TABLE `puzzles` RENAME COLUMN `no_meta` TO `feeds_nothing`;
ALTER TABLE `puzzle_answers` RENAME COLUMN `no_meta` TO `feeds_nothing`;
