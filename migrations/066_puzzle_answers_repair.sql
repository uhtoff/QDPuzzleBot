-- 066_puzzle_answers_repair.sql
-- Stage 2 makes "solved" derive from the answer count, so repair data that drifted
-- since 065 (answers edited through paths that only wrote puzzles.solution, legacy
-- lowercase rows, counts that disagree with the rows) before readers rely on it.
--
-- Safe to re-run: every statement only touches rows that are inconsistent.
-- Rows beside an empty, NULL or tick-only solution are cleared on purpose: the solution string wins, as in stage 1.
--
-- PRE-FLIGHT (run in EVERY environment; note the count, these are the puzzles step 2 rebuilds):
--   The DB user needs CREATE TEMPORARY TABLES (normally included in ALL on the database).
--   SELECT COUNT(*) FROM puzzles p JOIN (SELECT puzzle_id,
--       GROUP_CONCAT(answer ORDER BY position SEPARATOR '/') j
--       FROM puzzle_answers GROUP BY puzzle_id) a ON a.puzzle_id = p.id
--     WHERE REPLACE(a.j,' ','') <> REPLACE(TRIM(BOTH '/' FROM COALESCE(p.solution,'')),' ','');
--
-- POST-CHECK: the query above, and 065's first POST-CHECK, should each return 0
-- (or only rows explained by an empty middle fragment such as 'A//B', which
-- rebuild to the same rows every run).
--
-- The TEMPORARY table avoids MySQL error 1093 (deleting from a table the same
-- statement reads). migrate.py runs every statement on one connection, so it lives
-- for the whole file.

UPDATE `puzzle_answers` SET `answer` = UPPER(TRIM(`answer`))
WHERE BINARY `answer` <> BINARY UPPER(TRIM(`answer`));

CREATE TEMPORARY TABLE IF NOT EXISTS `repair_066` (`puzzle_id` INT PRIMARY KEY);

DELETE FROM `repair_066`;

INSERT INTO `repair_066` (`puzzle_id`)
SELECT p.id FROM `puzzles` p
JOIN (SELECT `puzzle_id`, GROUP_CONCAT(`answer` ORDER BY `position` SEPARATOR '/') j
      FROM `puzzle_answers` GROUP BY `puzzle_id`) a ON a.puzzle_id = p.id
WHERE REPLACE(a.j, ' ', '') <> REPLACE(TRIM(BOTH '/' FROM COALESCE(p.solution, '')), ' ', '');

DELETE a FROM `puzzle_answers` a JOIN `repair_066` r ON r.puzzle_id = a.puzzle_id;

INSERT INTO `puzzle_answers` (`puzzle_id`, `answer`, `position`, `created_at`)
SELECT f.id, f.frag, ROW_NUMBER() OVER (PARTITION BY f.id ORDER BY f.n), f.solve_time
FROM (
  SELECT p.id, p.solve_time, nums.n,
         UPPER(TRIM(SUBSTRING_INDEX(SUBSTRING_INDEX(p.solution, '/', nums.n), '/', -1))) AS frag
  FROM `puzzles` p
  JOIN (
    SELECT 1 n UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5
    UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9 UNION ALL SELECT 10
    UNION ALL SELECT 11 UNION ALL SELECT 12 UNION ALL SELECT 13 UNION ALL SELECT 14 UNION ALL SELECT 15
    UNION ALL SELECT 16 UNION ALL SELECT 17 UNION ALL SELECT 18 UNION ALL SELECT 19 UNION ALL SELECT 20
  ) nums ON nums.n <= LENGTH(p.solution) - LENGTH(REPLACE(p.solution, '/', '')) + 1
  WHERE p.solution IS NOT NULL AND p.solution <> ''
    AND NOT EXISTS (SELECT 1 FROM `puzzle_answers` a WHERE a.puzzle_id = p.id)
) f
WHERE f.frag <> '' AND f.frag <> '✅';

UPDATE `puzzles` p
SET p.expected_answers = (SELECT COUNT(*) FROM `puzzle_answers` a WHERE a.puzzle_id = p.id)
WHERE p.solved = 1
  AND p.expected_answers <> (SELECT COUNT(*) FROM `puzzle_answers` a WHERE a.puzzle_id = p.id);

UPDATE `puzzles` p
SET p.expected_answers = (SELECT COUNT(*) FROM `puzzle_answers` a WHERE a.puzzle_id = p.id) + 1,
    p.expected_answers_confirmed = 0
WHERE p.solved = 0
  AND EXISTS (SELECT 1 FROM `puzzle_answers` a WHERE a.puzzle_id = p.id)
  AND (SELECT COUNT(*) FROM `puzzle_answers` a WHERE a.puzzle_id = p.id) >= p.expected_answers;

DROP TEMPORARY TABLE `repair_066`;
