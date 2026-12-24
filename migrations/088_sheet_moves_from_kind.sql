-- 088_sheet_moves_from_kind.sql
-- Sheet engine, stage 3 (docs/superpowers/specs/2026-12-24-sheet-engine-design.md,
-- "Moving a tab").
--
-- sheet_moves.from_kind -- the sheet_files kind of the spreadsheet the tab left.
--   'own'   the old address is matched on the spreadsheet alone: the file held
--           only that puzzle, so any tab of it means the puzzle.
--   else    matched on spreadsheet and tab (a shared file).
-- '' is right for every row written before this: they are all solve moves, which
-- left the hunt's own spreadsheet.
-- SheetMovesFrom serves the lookup of an old address (/api/puzzles/by-sheet).
--
-- New kinds from this stage (no schema change): 'move' and 'unsolve' are rows
-- written already done, recording where a tab was; 'stub' is the note left in the
-- old place, pending until it is removed an hour later (from_sheet_id /
-- from_page_id name the stub itself).
--
-- Not re-runnable: a second apply fails loudly on the existing column.
--
-- PRE-FLIGHT (test, before the push; live has no sheet_moves until 086 ships):
-- expect only 'solve'.
--   SELECT kind, COUNT(*) FROM sheet_moves GROUP BY kind;
-- POST-CHECK (after the deploy has finished): expect every row to read ''.
--   SELECT from_kind, COUNT(*) FROM sheet_moves GROUP BY from_kind;

ALTER TABLE `sheet_moves`
  ADD COLUMN `from_kind` VARCHAR(10) NOT NULL DEFAULT '' AFTER `from_page_id`,
  ADD KEY `SheetMovesFrom` (`from_sheet_id`, `from_page_id`);
