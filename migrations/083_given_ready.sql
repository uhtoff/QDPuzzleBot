-- 083_given_ready.sql
-- Given answers stage 5 (docs/superpowers/specs/2026-12-17-given-answers-design.md,
-- "Stage 5: a mini's own table of its given answers").
--
-- puzzles.given_ready -- 1 means this mini's own tab has been made ready for its
-- parent's given answers: the tab is in the layout a target puzzle's tab has (the
-- columns opened at the left, the header one column right) and holds the table of
-- the given answers placed on the mini. It is what the sheet code reads to know
-- the tab's header is shifted (GoogleSheets._header_shift), so it is set only
-- after the tab has been laid out, and never cleared: the tab does not move back.
-- 0 (the default) is every existing puzzle, none of whose tabs has been laid out
-- this way.
--
-- Re-runnable only in the sense that a second apply fails loudly on the duplicate
-- column.
--
-- PRE-FLIGHT (test and live, before the push): expect 0 rows.
--   SHOW COLUMNS FROM puzzles LIKE 'given_ready';
-- POST-CHECK (after the deploy has finished): expect 0 until a puzzle with minis
-- has given answers.
--   SELECT COUNT(*) FROM puzzles WHERE given_ready <> 0;

ALTER TABLE `puzzles`
  ADD COLUMN `given_ready` TINYINT(1) NOT NULL DEFAULT 0 AFTER `header_layout`;
