-- 087_sheet_files.sql
-- Sheet engine, stage 1 (docs/superpowers/specs/2026-12-24-sheet-engine-design.md, "Files").
--
-- sheet_files -- one row per spreadsheet the bot manages for a hunt.
--   kind  'hunt'    the hunt's own spreadsheet (hunts.google_sheet_id)
--         'solved'  a tabs hunt's solved spreadsheet (hunts.solved_sheet_id)
--         'own'     one puzzle's file (puzzles.google_sheet_id; minis share their parent's)
--         'group'   a group's file, holding several puzzles (from a later stage)
-- The first three kinds are DERIVED from those columns and kept in step by
-- SheetFilesDb.sync_hunt; this file fills them in for every existing hunt.
-- Unique per hunt, not globally: old and test hunts may record the same spreadsheet.
-- utf8mb4_general_ci, as hunts.google_sheet_id and puzzles.google_sheet_id are: the
-- server default differs between MariaDB 10.11, MariaDB 12 and MySQL 8, and a join across
-- two collations fails (error 1267).
--
-- Not re-runnable: a second apply fails loudly on the existing table.
--
-- PRE-FLIGHT (test and live, before the push). First: expect 0 rows.
--   SHOW TABLES LIKE 'sheet_files';
-- Second: note the three numbers; they are what the backfill should make.
--   SELECT
--     (SELECT COUNT(*) FROM hunts WHERE google_sheet_id <> '') AS hunt_rows,
--     (SELECT COUNT(*) FROM hunts WHERE solved_sheet_id <> ''
--        AND solved_sheet_id <> COALESCE(google_sheet_id, '')) AS solved_rows,
--     (SELECT COUNT(*) FROM (SELECT DISTINCT p.hunt_id, p.google_sheet_id FROM puzzles p
--        JOIN hunts h ON h.id = p.hunt_id
--        WHERE p.google_sheet_id <> ''
--          AND p.google_sheet_id <> COALESCE(h.google_sheet_id, '')
--          AND p.google_sheet_id <> COALESCE(h.solved_sheet_id, '')) d) AS own_rows;
-- POST-CHECK (after the deploy has finished): the same three numbers.
--   SELECT kind, COUNT(*) FROM sheet_files GROUP BY kind;

CREATE TABLE `sheet_files` (
  `id`             INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `hunt_id`        INT(11)      NOT NULL,
  `spreadsheet_id` VARCHAR(100) NOT NULL,
  `kind`           VARCHAR(10)  NOT NULL,
  `created_at`     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `SheetFilesHuntSpreadsheet` (`hunt_id`, `spreadsheet_id`),
  KEY `SheetFilesSpreadsheet` (`spreadsheet_id`),
  CONSTRAINT `SheetFilesHuntID` FOREIGN KEY (`hunt_id`)
    REFERENCES `hunts` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

INSERT IGNORE INTO `sheet_files` (`hunt_id`, `spreadsheet_id`, `kind`)
  SELECT `id`, `google_sheet_id`, 'hunt' FROM `hunts` WHERE `google_sheet_id` <> '';

INSERT IGNORE INTO `sheet_files` (`hunt_id`, `spreadsheet_id`, `kind`)
  SELECT `id`, `solved_sheet_id`, 'solved' FROM `hunts` WHERE `solved_sheet_id` <> '';

INSERT IGNORE INTO `sheet_files` (`hunt_id`, `spreadsheet_id`, `kind`)
  SELECT DISTINCT p.`hunt_id`, p.`google_sheet_id`, 'own'
  FROM `puzzles` p JOIN `hunts` h ON h.`id` = p.`hunt_id`
  WHERE p.`google_sheet_id` <> '';
