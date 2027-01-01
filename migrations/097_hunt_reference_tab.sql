-- hunts.reference_sheet_page_id -- the id of the REFERENCE tab in the hunt's own
--   spreadsheet, so a link can open that tab and not whichever comes first.
--   NULL means it has not been found. 0 is a real tab id.
--
-- Written only by HuntJsonDb.set_reference_page.
--
-- NULL is right for every existing row: when the bot starts it looks for the tab
-- once in each unarchived hunt (PuzzleService.record_reference_pages).
-- Additive: code that does not know the column still runs.
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SELECT column_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'hunts'
--     AND column_name = 'reference_sheet_page_id';
-- POST-CHECK (a minute after the bot has started): expect 0 rows. A hunt listed
-- here has no tab called REFERENCE, or its spreadsheet could not be read.
--   SELECT id, name FROM hunts
--   WHERE archived = 0 AND google_sheet_id <> '' AND reference_sheet_page_id IS NULL;

ALTER TABLE `hunts`
  ADD COLUMN `reference_sheet_page_id` INT NULL DEFAULT NULL;
