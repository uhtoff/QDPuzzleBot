-- 089_sheet_moves_old_place.sql
-- Sheet engine, stage 3 follow-up: clearing the old place is a job the worker
-- finishes (rule agreed with the user 2026-12-24, after the stage 3 review).
--
-- A move copies the tabs, then removes the originals. If the bot restarts or
-- Sheets fails between the two, the originals used to stay live. Now the stub
-- row says which tabs are still to remove, and the worker removes them.
--
-- sheet_moves.old_pages -- on a 'stub' row only: a JSON list of the original
--   tab ids still to be removed from from_sheet_id. NULL once they are known
--   to be gone (and on every other kind of row). A file of a puzzle's own is
--   deleted only by a stub row whose old_pages is NULL.
-- sheet_moves.clear_at  -- when to try removing old_pages next (UTC). NULL when
--   there is nothing to remove. A failed try pushes it later.
-- NULL is right for every existing row: nothing was moved before this ran with
-- tabs left over, and a NULL row behaves exactly as it did.
--
-- sheet_moves.puzzle_id -- now NULL when its puzzle is deleted (was: the row was
--   deleted with it). A stub row has to outlive its puzzle, or the stub tab, or
--   the puzzle's old file, is never removed. The worker cancels any other
--   pending row whose puzzle is gone.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test, before the push; live has no sheet_moves until 086 ships):
-- expect one row naming SheetMovesPuzzleID (the constraint this file replaces).
--   SELECT constraint_name, delete_rule FROM information_schema.referential_constraints
--   WHERE constraint_schema = DATABASE() AND table_name = 'sheet_moves';
-- POST-CHECK (after the deploy has finished): expect SheetMovesPuzzleID to read
-- SET NULL and SheetMovesHuntID CASCADE (the same query), and no stub waiting:
--   SELECT COUNT(*) FROM sheet_moves WHERE old_pages IS NOT NULL;

ALTER TABLE `sheet_moves`
  ADD COLUMN `old_pages` TEXT NULL DEFAULT NULL AFTER `from_kind`,
  ADD COLUMN `clear_at` DATETIME NULL DEFAULT NULL AFTER `due_at`;

ALTER TABLE `sheet_moves` DROP FOREIGN KEY `SheetMovesPuzzleID`;

ALTER TABLE `sheet_moves` MODIFY `puzzle_id` INT(11) NULL DEFAULT NULL;

ALTER TABLE `sheet_moves`
  ADD CONSTRAINT `SheetMovesPuzzleID` FOREIGN KEY (`puzzle_id`)
    REFERENCES `puzzles` (`id`) ON DELETE SET NULL;
