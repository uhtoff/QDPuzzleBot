-- 082_given_matching_sheet.sql
-- Given answers stage 3 (docs/superpowers/plans/2026-12-18-given-answers-stage-3.md).
--
-- additional_sheets.given_matching -- 1 means the row is the bot's MATCHING TAB for
-- the puzzle's given answers (a bot-owned tab, not a solver's). 0 (the default) is an
-- ordinary extra sheet, which is what every existing row is by construction. A
-- hunt-level sheet (puzzle_id NULL) never carries the flag.
--
-- Re-runnable only in the sense that a second apply fails loudly on the duplicate
-- column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM additional_sheets LIKE 'given_matching';
-- POST-CHECK (after the deploy has finished): expect 0 until someone adds given answers.
--   SELECT COUNT(*) FROM additional_sheets WHERE given_matching <> 0;

ALTER TABLE `additional_sheets`
  ADD COLUMN `given_matching` TINYINT(1) NOT NULL DEFAULT 0 AFTER `solver_tab`;
