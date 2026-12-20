-- 081_given_answers.sql
-- Given answers (docs/superpowers/specs/2026-12-17-given-answers-design.md, plan
-- docs/superpowers/plans/2026-12-17-given-answers-stage-1.md).
--
-- puzzle_answers.given -- 1 means the row was HANDED OUT BY the puzzle (a clue
-- answer, a stage answer) and is never one of the puzzle's own answers: it does not
-- count toward k-of-n, solved state, puzzles.solution, announcements, the sheet
-- header or the board payload's `answers`. 0 (the default) is an ordinary answer,
-- which is what every existing row is by construction.
--
-- Re-runnable only in the sense that a second apply fails loudly on the duplicate
-- column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM puzzle_answers LIKE 'given';
-- POST-CHECK (after the deploy has finished): expect 0.
--   SELECT COUNT(*) FROM puzzle_answers WHERE `given` <> 0;

ALTER TABLE `puzzle_answers`
  ADD COLUMN `given` TINYINT(1) NOT NULL DEFAULT 0 AFTER `feeds_nothing`;
