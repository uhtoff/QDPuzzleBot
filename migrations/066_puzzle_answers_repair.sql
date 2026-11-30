-- 066_puzzle_answers_repair.sql
-- Stage 2 makes "solved" derive from the answer count, so repair data that drifted
-- since 065 (answers edited through paths that only wrote puzzles.solution, legacy
-- lowercase rows, counts that disagree with the rows) before readers rely on it.
--
-- Safe to re-run: every statement only touches rows that are inconsistent.
-- NOT safe to re-run after 070: from 070, answer_placements references
-- puzzle_answers.id ON DELETE CASCADE, so rebuilding a drifted puzzle's rows
-- (step 2) silently deletes every placement of its answers.
-- Rows beside an empty, NULL or tick-only solution are cleared on purpose: before
-- stage 2 ships, the solution string is the record stage 1 kept.
--
-- One entry, one answer (user decision 2026-11-26): a '/' can be part of ONE
-- answer, and from stage 2 the rows are the truth, so this never re-splits an
-- answer 065 kept whole. A puzzle has drifted when its rows, joined in position
-- order by the derivation rule ('/', or ' / ' when any answer holds a '/'), are
-- not EXACTLY (BINARY) its solution: no TRIM, no REPLACE.
-- A correct whole row for one of the six single answers containing '/' that 065
-- lists by HEX equals its solution, so it is never selected; one that old 065
-- (before 3652821) or stage 1 code already split IS selected, and rebuilds as
-- ONE row. A drifted puzzle is rebuilt by 065's own INSERTs (copied below, the
-- kept-whole rule included, plus UPPER), so it gets exactly what the backfill
-- would give. Exact comparison also re-selects quirky solutions that
-- 065 split on purpose (a trailing '/', spaces around '/', a tick piece, a
-- lower-case solution) and rebuilds them to the same texts: new row ids, same
-- answers -- harmless before stage 3, when nothing refers to row ids yet.
--
-- PRE-FLIGHT (run in EVERY environment; note the count, these are the puzzles step 2 rebuilds):
--   The DB user needs CREATE TEMPORARY TABLES (normally included in ALL on the database).
--   SELECT COUNT(*) FROM puzzles p JOIN (SELECT puzzle_id,
--       CASE WHEN MAX(INSTR(answer, '/')) > 0
--            THEN GROUP_CONCAT(answer ORDER BY position SEPARATOR ' / ')
--            ELSE GROUP_CONCAT(answer ORDER BY position SEPARATOR '/') END j
--       FROM puzzle_answers GROUP BY puzzle_id) a ON a.puzzle_id = p.id
--     WHERE BINARY a.j <> BINARY COALESCE(p.solution,'');
--
-- POST-CHECK: 065's first POST-CHECK should return 0. The query above returns
-- only puzzles whose solution 065 splits on purpose (quirks above, an empty
-- middle fragment such as 'A//B'); they rebuild to the same texts every run.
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
JOIN (SELECT `puzzle_id`,
             CASE WHEN MAX(INSTR(`answer`, '/')) > 0
                  THEN GROUP_CONCAT(`answer` ORDER BY `position` SEPARATOR ' / ')
                  ELSE GROUP_CONCAT(`answer` ORDER BY `position` SEPARATOR '/') END j
      FROM `puzzle_answers` GROUP BY `puzzle_id`) a ON a.puzzle_id = p.id
WHERE BINARY a.j <> BINARY COALESCE(p.solution, '');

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
    AND HEX(p.solution) NOT IN (
  '282FE29795E383AEE29795292F',
  '602F2F2F2F205C2F205C5C2F5C2F202F205C2F2F60',
  '605C2F2F2F2F5C2F5C205C202F2F202F5C2F5C60',
  '605C2F2F2F5C2F5C5C5C5C5C2F5C2F5C2F5C5C5C2F60',
  '602F2F202F205C5C5C2F202F2060',
  '602F2F5C5C2F5C2F5C2F5C5C5C5C60')
    AND NOT EXISTS (SELECT 1 FROM `puzzle_answers` a WHERE a.puzzle_id = p.id)
) f
WHERE f.frag <> '' AND f.frag <> '✅';

INSERT INTO `puzzle_answers` (`puzzle_id`, `answer`, `position`, `created_at`)
SELECT p.id, UPPER(TRIM(p.solution)), 1, p.solve_time
FROM `puzzles` p
WHERE HEX(p.solution) IN (
  '282FE29795E383AEE29795292F',
  '602F2F2F2F205C2F205C5C2F5C2F202F205C2F2F60',
  '605C2F2F2F2F5C2F5C205C202F2F202F5C2F5C60',
  '605C2F2F2F5C2F5C5C5C5C5C2F5C2F5C2F5C5C5C2F60',
  '602F2F202F205C5C5C2F202F2060',
  '602F2F5C5C2F5C2F5C2F5C5C5C5C60')
  AND NOT EXISTS (SELECT 1 FROM `puzzle_answers` a WHERE a.puzzle_id = p.id);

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
