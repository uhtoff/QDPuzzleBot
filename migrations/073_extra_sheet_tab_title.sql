-- 073_extra_sheet_tab_title.sql
-- additional_sheets.tab_title: the extra sheet's tab title as the bot last saw it
-- in a files-mode puzzle's own spreadsheet. The tab poller (bot/cogs/sheet_activity.py)
-- registers tabs solvers add there, drops ones they delete, and follows renames:
-- a rename is a title that differs from this one. NULL = not seen yet (every row
-- before this migration, and every tab-hunt extra): the first sight records the
-- title without renaming, since a bot-made tab's title ("name (Puzzle)") is not
-- its stored puzzle_name.
--
-- PRE-FLIGHT: none needed. Additive and NULL by default, which is exactly "not
-- seen yet", so no existing row needs a value. Checked: no existing column of this
-- name. The dataclass gains the field in the same commit, and the generic commit
-- writes every field, so this must apply before the new code runs -- deploy.sh
-- migrates before the restart.
--
-- Plain ADD COLUMN (no IF NOT EXISTS: MariaDB-only, CI's MySQL 8 rejects it).
ALTER TABLE `additional_sheets`
  ADD COLUMN `tab_title` VARCHAR(250) NULL DEFAULT NULL;
