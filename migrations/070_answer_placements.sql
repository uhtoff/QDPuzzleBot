-- 070_answer_placements.sql
-- Multiple answers, stage 3: which tag groups each answer is placed on.
--   1. answer_placements: one row per (answer, feeds target). Both FKs cascade, so
--      deleting an answer row or a group drops its placements.
--   2. puzzles.no_meta: the "feeds no meta" flag (renamed feeds_nothing by 072).
--   3. Backfill: every existing answer is placed on every feeds target its puzzle
--      is tagged into (today's behaviour preserved).
--
-- Header added after it was applied (review 2026-11-29); the SQL is unchanged.
--
-- NOT safe to re-run. Step 1 is IF NOT EXISTS, but step 2 fails loudly on the
-- existing column, and step 3 would put back every placement a user has removed
-- since. After a partial failure, run only the statements that did not apply,
-- by hand, and record the migration as applied. Step 3 is safe to run by hand
-- only before anyone has edited placements.
CREATE TABLE IF NOT EXISTS `answer_placements` (
  `answer_id` INT NOT NULL,
  `tag_group_id` INT NOT NULL,
  `confirmed` TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`answer_id`, `tag_group_id`),
  KEY `answer_placements_group` (`tag_group_id`),
  CONSTRAINT `answer_placements_answer_fk` FOREIGN KEY (`answer_id`) REFERENCES `puzzle_answers` (`id`) ON DELETE CASCADE,
  CONSTRAINT `answer_placements_group_fk` FOREIGN KEY (`tag_group_id`) REFERENCES `tag_group` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

ALTER TABLE `puzzles` ADD COLUMN `no_meta` TINYINT(1) NOT NULL DEFAULT 0;

-- Today's behaviour preserved: every answer is placed on every eligible feeds target.
INSERT IGNORE INTO `answer_placements` (`answer_id`, `tag_group_id`)
SELECT a.id, t.tag_group_id
FROM puzzle_answers a
JOIN tags t ON t.puzzle_id = a.puzzle_id AND t.edge_type = 'feeds'
JOIN tag_group g ON g.id = t.tag_group_id AND g.target_puzzle_id > 0;
