-- 090_group_files.sql
-- Sheet engine, stage 4 (docs/superpowers/specs/2026-12-24-sheet-engine-design.md,
-- "Files" and "The deliberate moves"): a group can have a file.
--
-- tag_group.google_sheet_id   -- the spreadsheet that is this group's file; '' for
--   none. Several groups may name the same one. Written only by
--   TagGroupJsonDb.set_file, never by a whole-object commit.
-- sheet_files.forming_group_id -- on a 'group' row: the group that formed the file
--   (the others joined it). NULL on every other kind. No foreign key: a deleted
--   group's file passes to the next group that names it, in code.
-- sheet_files.in_solved_folder -- on a 'group' row: whether the file is in the
--   hunt's Solved folder (it goes there once every group whose file it is has a
--   solved target). 0 on every other kind; nothing reads it there.
-- sheet_files.last_edit_at     -- on a 'group' row: when a person last edited the
--   file (UTC), from the Drive poll. A puzzle's own file marks its puzzle instead.
-- puzzles.sheet_moved_once     -- the puzzle's sheet has been moved on purpose, or
--   by its first move-tag (13 December rule 3), so a later move-tag leaves it
--   where it is. Written only by PuzzleJsonDb.mark_sheet_moved_once.
--
-- The defaults are right for every existing row: no group has a file and no sheet
-- has been moved by one of these moves. Nothing to backfill.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT table_name, column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND (
--     (table_name = 'tag_group' AND column_name = 'google_sheet_id') OR
--     (table_name = 'sheet_files' AND column_name IN
--        ('forming_group_id', 'in_solved_folder', 'last_edit_at')) OR
--     (table_name = 'puzzles' AND column_name = 'sheet_moved_once'));
-- POST-CHECK (after the deploy has finished): the same query returns 5 rows, and
--   SELECT (SELECT COUNT(*) FROM tag_group WHERE google_sheet_id <> '') AS group_files,
--          (SELECT COUNT(*) FROM puzzles WHERE sheet_moved_once <> 0) AS moved;
-- returns 0 and 0.

ALTER TABLE `tag_group`
  ADD COLUMN `google_sheet_id` VARCHAR(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci
    NOT NULL DEFAULT '';

ALTER TABLE `sheet_files`
  ADD COLUMN `forming_group_id` INT(11) NULL DEFAULT NULL AFTER `kind`,
  ADD COLUMN `in_solved_folder` TINYINT(1) NOT NULL DEFAULT 0 AFTER `forming_group_id`,
  ADD COLUMN `last_edit_at` DATETIME NULL DEFAULT NULL AFTER `in_solved_folder`;

ALTER TABLE `puzzles`
  ADD COLUMN `sheet_moved_once` TINYINT(1) NOT NULL DEFAULT 0;
