-- 091_hunts_shared_unassigned_sheet.sql
-- Sheet engine: where a puzzle with no group keeps its sheet in a `groups` hunt
-- (user, 2026-12-25).
--
-- hunts.shared_unassigned_sheet -- 1 (the default): a puzzle made outside any
--   group is a tab in the hunt's own (Reference) spreadsheet, with the other
--   ungrouped puzzles. 0: it gets a spreadsheet of its own. Either way its first
--   move onto a target takes its sheet into that group's file.
--   Read ONLY in a hunt whose sheet_mode is 'groups': a tabs hunt keeps every
--   puzzle as a tab and a files hunt gives every puzzle a file, whatever this says.
--   Written only by HuntJsonDb.set_shared_unassigned_sheet, never by a whole-object
--   commit.
--
-- The default is right for every existing row: no live or test hunt is in groups
-- mode (the mode arrives with this deploy), so nothing reads the column yet.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push). First: expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'hunts'
--     AND column_name = 'shared_unassigned_sheet';
-- Second: expect 0 (no hunt is in groups mode, so the default changes nothing).
--   SELECT COUNT(*) FROM hunts WHERE sheet_mode = 'groups';
-- POST-CHECK (after the deploy has finished): expect every hunt to read 1.
--   SELECT shared_unassigned_sheet, COUNT(*) FROM hunts GROUP BY shared_unassigned_sheet;

ALTER TABLE `hunts`
  ADD COLUMN `shared_unassigned_sheet` TINYINT(1) NOT NULL DEFAULT 1;
