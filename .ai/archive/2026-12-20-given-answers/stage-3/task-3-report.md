# Task 3 report: the sheet cog

**Status:** DONE. Commit `ad80a436` on `given-answers-3` (not pushed).

## What was built

All changes are in `bot/cogs/puzzles_gsheet.py`.

- **(A)** `ensure_matching_tab(page_id, spreadsheet_id=None, *, layout=HUNT_LAYOUT, upper_name=MATCHING_METAS_TABLE_NAME, lower_name=MATCHING_FEEDERS_TABLE_NAME)` now builds every part of its batch from the layout and the two names:
  - the header cells, from `upper_header` / `lower_header` at `upper_row` / `lower_row`;
  - the two Tables (names from the arguments, widths from `len(header)`);
  - the hidden key column;
  - the grey rule: `layout.grey_rule_formula()`, starting at `lower_row + 1`, spanning `len(lower_header)` columns;
  - the `index 0` request, sent only when `layout.pin_first`.

  `write_matching_header_rows(page_id, spreadsheet_id=None, *, layout=HUNT_LAYOUT)` writes `layout.header_rows()`, and `ensure_matching_tab` passes its layout on to it. The `MATCHING_*` class constants are still in place.
- **(B)** `_moved_table_renames` now loops over `page_table_renames(old_page, new_page)` and uses the existing match rule for each name: an exact match, or the name followed by `_` (which covers the `_N` suffix copyTo adds). It renames at most one Table per name, only on the moved sheet, and adds no check for an existing target name, which is what the old code did for the contribution Table. When there is only a contribution Table, the output is the same as before (the existing parametrised tests pass unedited).
- **(C)** New `_extra_takes_header(sheet)` returns `not sheet.solver_tab and not sheet.given_matching`. `_extra_header_requests` (used by solve and unsolve) and the compact-answer loop in `update_solution` both check it now, where before they checked only `solver_tab`. Moving and re-colouring are unchanged for every extra. `bot/core/puzzle_service.py` was not changed, because the cog decides which extras get a header.

## Snapshot (ruling 1)

Before touching the cog, a scratch script called the unmodified `ensure_matching_tab(900)` and `write_matching_header_rows(900)` through the same fake the test uses. I pasted its pprint output into `tests/test_given_matching_tab_requests.py` as literals:
- `HUNT_SNAPSHOT_RESULT`;
- `HUNT_SNAPSHOT_BATCHES`: the spreadsheet id plus the full request list;
- `HUNT_SNAPSHOT_TYPED`: the spreadsheet id, range and values.

The repo has no `tests/fixtures/` folder, so the snapshot is inline. It is not derived from `HUNT_LAYOUT`.

Two snapshot tests run against it: `test_hunt_layout_batch_is_unchanged` and `test_hunt_header_rows_rewrite_is_unchanged` (the standalone `!rebuild_matching` path). Both ran **green against the unmodified cog** (`2 passed in 0.10s`, `git diff --stat` empty at that point), before the refactor.

## Ruling 4: every path that writes a header into extra tabs

| Site (current file:line) | Path | Before, for a matching extra | Now |
|---|---|---|---|
| puzzles_gsheet.py:840 `_extra_header_requests` (called at :911 in `move_puzzle_to_solved_sheet`) | solve: tabs hunt with a solved spreadsheet, tabs hunt without one, files hunt (own file), files hunt (a mini's tab in its parent's file) | wrote the solve header (solution, "Solved", green cell) into it | skipped through `_extra_takes_header`. The move to the end, the green tab and the cross-spreadsheet move are unchanged |
| puzzles_gsheet.py:840 `_extra_header_requests` (called at :810 in `restore_puzzle_from_solved_sheet`) | unsolve: tabs and files | wrote the unsolve header (cleared cells, un-greened) | skipped. The move back, the move to `restore_index` and the colour revert are unchanged |
| puzzles_gsheet.py:870 `update_solution`, compact extras loop | answer update / partial answers in a compact header | wrote the answer into its status cell (a row-1 cell, where the matching tab has formulas) | skipped, like a solver tab |
| puzzles_gsheet.py:1343 `rename_extra_tabs` | puzzle rename | retitled the tab only, with no cell writes | unchanged: the matching tab is still retitled, which is wanted (tested) |
| puzzles_gsheet.py:1365 `create_additional_spreadsheet` | `!add_sheet` | writes a header into a tab it has just made (not used for the matching tab) | unchanged |
| puzzles_gsheet.py:459 `update_puzzle_info` (`page_id=` form) | rename / name hyperlink | every caller passes the main tab only (cog :642, :1192; service :866, :1019). It never reaches an extra | unchanged |
| `_puzzle_tab_header_requests` callers (generate_puzzle_tab, promote, demote, `create_additional_spreadsheet`) | create / promote / demote | main tab, or a brand-new extra in `create_additional_spreadsheet` | unchanged |
| puzzle_service.py :1224 / :3144 / :3221 / :3596 / :5110 | orphan scan, commit after solve or unsolve, delete, rename | no header writes (ids, commits, deletes, retitle) | unchanged |

## RED / GREEN

RED: I put the pre-change cog back (`git show HEAD~1:bot/cogs/puzzles_gsheet.py > bot/cogs/puzzles_gsheet.py`), ran the focused command, then restored the file with `git checkout HEAD -- bot/cogs/puzzles_gsheet.py`. The working tree was clean afterwards.
```
11 failed, 14 passed in 0.27s
```
- Failed: the 2 given-layout tests (unexpected `layout` keyword), the 7 header tests (updateCells sent for sheet 802), and the 2 new rename tests (`{} == {'T1': 'GivenMinis 777', ...}`).
- Passed: both snapshot tests, the rename-retitles test (that behaviour existed already), and all pre-existing tests.

GREEN:
- Focused command (`test_given_matching_tab_requests`, `test_given_matching_tab_untouched_by_headers`, `test_matching_tab_requests`, `test_move_puzzle_sheet_ordering`): `25 passed`.
- Wider set (the Step 4 files plus every `tests/test_matching_*.py`, `test_contribution_table_requests`, `test_reconcile_whole_rows`, `test_sheet_ordering`): `294 passed in 1.54s`.
- Full suite after the last code edit: `timeout 600 $PY -m pytest tests/ -q` gave **6081 passed, 0 skipped, 2 warnings**. That is 6056 from the last clean run plus the 25 new tests. Both warnings are the existing discord.py DeprecationWarning.
- `ruff check`: All checks passed.
- `basedpyright --pythonpath $PY bot/`: 0 errors, 0 warnings.

## Mutation proofs

Each mutation was made with sed and restored by editing the line back (not by `git checkout`). Each restore was confirmed by grep.

- **(a)** `_extra_takes_header` changed to `return not sheet.solver_tab`. **7 failed**: every solve and unsolve test (tabs with a solved spreadsheet, tabs without one, files own file, files mini, unsolve tabs, unsolve files) and the compact answer test. Example failure: `assert ([{'updateCell...}] == []` with an `updateCells` on sheetId `'802'`.
- **(b)** `renames = {contribution_table_name(old_page): contribution_table_name(new_page)}`. **2 failed**: `test_a_moved_matching_tabs_tables_are_renamed_for_the_new_page` and `test_every_page_derived_table_on_the_tab_is_renamed_once`. The 6 pre-existing move tests stayed green.
- **(c)** The pin request changed to `if False else []`, so the default call drops the `index 0` request. **1 failed**: `test_hunt_layout_batch_is_unchanged`.

## Tests added

- `tests/test_given_matching_tab_requests.py` (new): the two snapshot tests, `test_given_layout_batch` (built from the brief's assertions), and `test_given_header_rows_rewrite_takes_the_layout`.
- `tests/test_given_matching_tab_untouched_by_headers.py` (new): the puzzle has a plain extra (801), the matching extra (802) and a solver tab (803).
  - Every solve and unsolve test asserts three things: the plain extra gets updateCells; the matching extra and the solver tab get no header requests; and the placement requests for both (index and tabColor) equal the plain extra's once re-addressed to the same sheet id.
  - The solve tests also check the pages handed to `move_puzzle_sheet` (`[801, 802, 803, main]`) and the new ids and flags.
  - The file also covers the compact `update_solution`, and `rename_extra_tabs` retitling the matching tab with no cell writes.
- `tests/test_move_puzzle_sheet_ordering.py`: 2 new tests added. No existing test was edited.

## Files changed

- `bot/cogs/puzzles_gsheet.py`
- `tests/test_given_matching_tab_requests.py` (new)
- `tests/test_given_matching_tab_untouched_by_headers.py` (new)
- `tests/test_move_puzzle_sheet_ordering.py` (extended)

## Concerns

- In the header tests, "header" means every request on the tab other than `updateSheetProperties`. That is right for today's solve and unsolve batches, but a future solve step that sets a sheet property other than index or tabColor would count as placement.
- `_moved_table_renames` keeps the existing prefix rule (`old_name + "_"`), so a solver Table named, say, "GivenMinis 900_notes" on the moved tab would be renamed. That is the same quirk the contribution Table already had; I left it alone under ruling 3.
- `_extra_takes_header` reads `sheet.given_matching` directly. A test or caller that passes a bare MagicMock as an extra would read it as truthy and skip the header. No existing test does this: the full suite is green.
