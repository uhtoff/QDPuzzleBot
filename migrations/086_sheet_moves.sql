-- 086_sheet_moves.sql
-- Sheet engine, stage 0 (docs/superpowers/specs/2026-12-24-sheet-engine-design.md).
--
-- sheet_moves -- one row per tab move the bot has been asked to make later, or
-- has made. Every push restarts the bot, so a move that waits has to be saved.
--   kind            'solve': a solved tab going to the hunt's solved spreadsheet,
--                   15 minutes after the solve. Later stages add kinds.
--   from_sheet_id / from_page_id   where the tab was when the move was asked for.
--   to_sheet_id / to_page_id       where it went ('' until done).
--   due_at          when to do it (UTC). A failed try pushes it later.
--   attempts        failed tries so far.
--   done_at / cancelled_at         both NULL = still pending.
-- Rows go with their puzzle and their hunt (ON DELETE CASCADE).
--
-- COLLATE was added to this file on 2026-12-24, after it had been applied on test
-- (MariaDB 10.11, whose default for utf8mb4 is already utf8mb4_general_ci). Check with:
--   SELECT column_name, collation_name FROM information_schema.columns
--   WHERE table_schema = DATABASE() AND table_name = 'sheet_moves' AND collation_name IS NOT NULL;
-- Anything other than utf8mb4_general_ci is put right by:
--   ALTER TABLE sheet_moves CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;
--
-- Not re-runnable: a second apply fails loudly on the existing table.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW TABLES LIKE 'sheet_moves';
-- POST-CHECK (after the deploy has finished): expect 0 until a tabs hunt with a
-- solved spreadsheet solves a puzzle.
--   SELECT COUNT(*) FROM sheet_moves;

CREATE TABLE `sheet_moves` (
  `id`            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `hunt_id`       INT(11)      NOT NULL,
  `puzzle_id`     INT(11)      NOT NULL,
  `kind`          VARCHAR(20)  NOT NULL,
  `from_sheet_id` VARCHAR(100) NOT NULL DEFAULT '',
  `from_page_id`  VARCHAR(100) NOT NULL DEFAULT '',
  `to_sheet_id`   VARCHAR(100) NOT NULL DEFAULT '',
  `to_page_id`    VARCHAR(100) NOT NULL DEFAULT '',
  `due_at`        DATETIME     NOT NULL,
  `attempts`      INT          NOT NULL DEFAULT 0,
  `done_at`       DATETIME     NULL DEFAULT NULL,
  `cancelled_at`  DATETIME     NULL DEFAULT NULL,
  `created_at`    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `SheetMovesPending` (`done_at`, `cancelled_at`, `due_at`),
  KEY `SheetMovesPuzzle` (`puzzle_id`),
  CONSTRAINT `SheetMovesHuntID` FOREIGN KEY (`hunt_id`)
    REFERENCES `hunts` (`id`) ON DELETE CASCADE,
  CONSTRAINT `SheetMovesPuzzleID` FOREIGN KEY (`puzzle_id`)
    REFERENCES `puzzles` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
