-- 092_sheet_files_notes_page.sql
-- Sheet engine: a plain group (one with no target puzzle) gets a spreadsheet of
-- its own (user, 2026-12-25). A spreadsheet cannot be empty, so its file is made
-- with one tab, a notes tab named after the group, which belongs to the group and
-- stays first.
--
-- sheet_files.notes_page_id -- on a 'group' row: the tab id of that notes tab; ''
--   when the file has none (a file that began as a target puzzle's own, and every
--   other kind of row). Puzzle tabs are never placed to its left.
--
-- '' is right for every existing row: no file has a notes tab.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'sheet_files'
--     AND column_name = 'notes_page_id';
-- POST-CHECK (after the deploy has finished): expect 0.
--   SELECT COUNT(*) FROM sheet_files WHERE notes_page_id <> '';

ALTER TABLE `sheet_files`
  ADD COLUMN `notes_page_id` VARCHAR(20) NOT NULL DEFAULT '' AFTER `last_edit_at`;
