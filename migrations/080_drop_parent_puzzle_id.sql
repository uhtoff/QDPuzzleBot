-- 080_drop_parent_puzzle_id.sql
-- Stage 3b of the subpuzzle tag (docs/superpowers/specs/2026-12-11-subpuzzle-tag-design.md):
-- the old record of a mini goes. A mini is a puzzle with a `subpuzzle` tag onto its
-- parent's group (078, 079); nothing has read `puzzles.parent_puzzle_id` since stage 2a
-- or written it since stage 3a, and nothing reads the 'Mini' / 'Minimeta' values that
-- create_mini used to put in `puzzle_type`.
--   1. `puzzle_type` is emptied on every row still holding 'Mini' or 'Minimeta' (the
--      column is the solvers' own free-form label; '' is what a cleared type holds).
--      The comparison follows the column's collation, so 'mini' / 'MINIMETA' go too.
--   2. the foreign key `fk_puzzle_parent` (007) and the column are dropped in one ALTER.
--
-- PRE-FLIGHT: ship ONLY after stage 3a (725361ab, the code stops writing the column and
-- the two types) is live on the instance. Before that, the running process still writes
-- `parent_puzzle_id` on every puzzle commit in the migrate -> restart window, and fails.
-- Run on test and on live before the push, and read every row:
--   the foreign key is there under the name this drops (expect exactly one row):
--     SELECT CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE
--     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'puzzles'
--       AND COLUMN_NAME = 'parent_puzzle_id' AND REFERENCED_TABLE_NAME IS NOT NULL;
--   the rows statement 1 will empty (note the counts; look for a type that reads as if
--   a solver typed it, e.g. on a puzzle that is not a mini and never had minis):
--     SELECT puzzle_type, COUNT(*) FROM puzzles WHERE puzzle_type IN ('Mini', 'Minimeta') GROUP BY puzzle_type;
--   both 078 CHECK queries (ops/subpuzzle/check-2a.sh pre <database>, from the commit
--   BEFORE this one) -- a mini made since stage 3a is listed (its column is NULL): that
--   is expected. Any other row: stop.
--
-- Not safe to re-run after it applied (the ALTER fails on a missing key); migrate.py
-- records it, so it runs once. Statement 1 alone is harmless to repeat.
--
-- CHECK (after the push; expect no rows from either):
--     SELECT COLUMN_NAME FROM information_schema.COLUMNS
--     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'puzzles' AND COLUMN_NAME = 'parent_puzzle_id';
--     SELECT id FROM puzzles WHERE puzzle_type IN ('Mini', 'Minimeta');

UPDATE `puzzles` SET `puzzle_type` = '' WHERE `puzzle_type` IN ('Mini', 'Minimeta');

ALTER TABLE `puzzles`
  DROP FOREIGN KEY `fk_puzzle_parent`,
  DROP COLUMN `parent_puzzle_id`;
