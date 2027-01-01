-- Priority follows what a puzzle feeds (bot/core/priority.py): only what a person
-- chose is stored, and what is shown is worked out.
--
--   puzzles.priority       what a person set; NULL when nobody has. Until now every
--                          new puzzle was written as 'medium', so those rows become
--                          NULL: a 'medium' somebody picked cannot be told apart.
--   puzzles.priority_kept  1 when it was set while everything the puzzle feeds was
--                          solved, so it is shown although nothing needs the puzzle.
--   tag_group.priority     a plain group's own (one with no target puzzle); NULL when
--                          nobody has set it.
--
-- Written only by PuzzleJsonDb.set_priority / clear_priority_kept and
-- TagGroupJsonDb.set_priority.
--
-- Code from before this migration still runs: it shows a NULL priority as blank.
--
-- Not re-runnable: a second apply fails loudly on the existing columns.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows from the first. The
-- second is for the record: how many rows the UPDATE below will clear.
--   SELECT table_name, column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE()
--     AND ((table_name = 'puzzles' AND column_name = 'priority_kept')
--       OR (table_name = 'tag_group' AND column_name = 'priority'));
--   SELECT priority, COUNT(*) FROM puzzles GROUP BY priority;
-- POST-CHECK (after the deploy has finished): no 'medium' row from before it, and 0
-- groups until somebody sets one.
--   SELECT priority, COUNT(*) FROM puzzles GROUP BY priority;
--   SELECT COUNT(*) FROM tag_group WHERE priority IS NOT NULL;

ALTER TABLE `puzzles`
  ADD COLUMN `priority_kept` TINYINT(1) NOT NULL DEFAULT 0;

ALTER TABLE `tag_group`
  ADD COLUMN `priority` VARCHAR(50) NULL DEFAULT NULL;

UPDATE `puzzles` SET `priority` = NULL WHERE `priority` IN ('medium', '');
