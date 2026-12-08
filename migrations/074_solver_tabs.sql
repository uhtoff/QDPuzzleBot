-- 074_solver_tabs.sql
-- Tabs solvers add in a files-mode puzzle's own file are theirs (user, 2026-12-08).
--   additional_sheets.solver_tab   1 = the tab poller registered it (a solver made it):
--                                  listed like any extra, but the bot never writes its
--                                  cells; it only turns the tab green on solve (back on
--                                  unsolve) and moves it with the puzzle's tabs.
--                                  Removing it unlists it and leaves the tab.
--   ignored_file_tabs              solver tabs someone removed from the list, so the
--                                  poller does not register them again. Read only by
--                                  the poller.
--
-- Backfill: rows the poller registered before this column have tab_title equal to
-- puzzle_name (it stores the tab's title as both). A bot-made extra's tab title is
-- "name (Puzzle)", so it does not match -- unless a solver renamed it, which then
-- counts as theirs. Only test has 073's poller rows; live has none.
--
-- PRE-FLIGHT: none needed. The column is additive with a default meaning "bot-made",
-- which is right for every row the backfill does not touch, and the table is new.
-- The dataclass gains solver_tab in the same commit and the generic commit writes
-- every field, so this must apply before the new code runs -- deploy.sh migrates
-- before the restart.
--
-- Plain ADD COLUMN (no IF NOT EXISTS: MariaDB-only, CI's MySQL 8 rejects it).
ALTER TABLE `additional_sheets`
  ADD COLUMN `solver_tab` TINYINT(1) NOT NULL DEFAULT 0;

UPDATE `additional_sheets` SET `solver_tab` = 1
  WHERE `tab_title` IS NOT NULL AND `tab_title` = `puzzle_name`;

CREATE TABLE IF NOT EXISTS `ignored_file_tabs` (
  `google_sheet_id` VARCHAR(100) NOT NULL,
  `google_page_id` VARCHAR(50) NOT NULL,
  PRIMARY KEY (`google_sheet_id`, `google_page_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- The poller also listed older files' hidden "Tab template" (files made 1 Nov - 2 Dec
-- kept it). It no longer lists template tabs; drop the rows it made for them (test
-- only). Poller rows only: a bot-made extra's tab title is "name (Puzzle)".
DELETE FROM `additional_sheets`
  WHERE `tab_title` = `puzzle_name` AND `puzzle_name` IN ('Tab template', 'Meta Tab template');
