# Task 6 report: upgrade existing roll-ups with the Image column

Status: DONE. Commit 28b739b3 (on the worktree branch, not pushed).

## Implemented
- `GoogleSheets._upgrade_contribution_image_column(puzzle, spreadsheet_id, snapshot) -> bool`
  in bot/cogs/puzzles_gsheet.py (just above render_contribution).
  - Skips (False, nothing read or sent) when snapshot is None or the puzzle is a mini.
  - Finds the tab + own Table in the snapshot (select_table / contribution_table_name),
    reads the Table's header row (key_col .. max(end_col, key_col+5)).
  - Upgrades only if header[:4] == LEGACY_CONTRIBUTION_HEADER and not contribution_has_image.
  - One batch_update, in order: insertRange {startRow=header_row, endRow=gridProperties.rowCount,
    startCol=key_col+4, endCol=key_col+5}, shiftDimension COLUMNS; updateCells "Image" at
    (header_row, key_col+4), fields userEnteredValue (same as _contribution_table_requests'
    header, which writes values only, no format); updateTable {tableId, range widened by one
    column, rows unchanged}, fields "range".
  - Any exception: logger.exception, return False.
- render_contribution: ensure -> upgrade -> reconcile; when the upgrade was sent, snapshot is
  set to None so reconcile_table refetches and sees the new header and range (5-cell rows).
- docs/hand-tests/2026-12-19-rollup-image-column.md: tracked, marked "not yet run", setup +
  7 ordered checks from the brief, the fallback, and the known limit (solver column named
  "Image" right after Content reads as already upgraded).

## Tests (tests/test_contribution_table_requests.py, 6 new)
- legacy header + Theory -> exactly one batch: insertRange rows 3..1000, cols 4..5, COLUMNS
  first; "Image" cell; updateTable widening 0..5 -> 0..6; no insertDimension.
- header already has Image -> nothing sent.
- given header key/Answer/Length/Notes -> nothing sent.
- snapshot None -> nothing read or sent.
- batch_update raises -> False, no exception; the following render (real reconcile_table)
  writes a 4-cell data row.
- render order: upgrade before reconcile; reconcile gets sheet_snapshot=None after an upgrade.

## TDD
- RED: `timeout 300 pipenv run python -m pytest tests/test_contribution_table_requests.py -q -k upgrade`
  -> 6 failed (AttributeError: no _upgrade_contribution_image_column; order test failed too).
- GREEN: whole file -> 82 passed.
- Mutation: insert startColumnIndex image_col+1 -> the insert test red
  ({'startColumnIndex': 5} != 4); restored by editing back -> 82 passed.

## Gates
- Full suite: 6248 passed (6242 + 6), 0 failed, 0 skipped.
- basedpyright bot/: 0 errors. ruff check bot tests: clean.

## Self-review / concerns
- Three pre-existing render tests stub _ensure_contribution_table to return True (not a list);
  the upgrade then hits its except path and logs an exception (tests still pass, they never
  assert on logs). Left the tests unchanged.
- Live Sheets behaviour unverified (hand-test checks 1-2): whether insertRange at the Table's
  right edge widens the Table (updateTable is sent regardless; if it errors live, the whole
  batch fails atomically and the render falls back to 4 columns - drop updateTable then), and
  whether a full-width grid grows a column rather than dropping the last one's cells.
- Each render of a legacy target costs one extra header read (values_get) until upgraded;
  already-upgraded Tables also pay that one read per render.

# Fix round 1 (commit bd2d828d)

## Changes
1. Upgrade batch_update now passes retry_ambiguous=False (matches reconcile_table's inserts).
2. `_image_upgrade_decided()` memo on the cog (same pattern as `_written_rows_cache`), keyed
   (spreadsheet_id, page_id, tableId). Recorded when the header is not legacy (already has
   Image, given table, anything else), after the batch is sent, and on any exception once the
   Table is known. A memoised key returns False before the header read.
3. The three older render tests' fake_ensure now return None (real just-created contract).
4. New test: upgrade succeeds, then the REAL reconcile_table runs against a refetched
   sheet_list showing the widened Table and a header with Image; asserts 5-cell rows.

Existing test changed: test_upgrade_failure_returns_false_and_the_render_writes_four_cells now
asserts 1 attempt (was 2): the failed upgrade is memoised so the render does not retry it. The
4-cell write assertion is unchanged.

## Covering tests (tests/test_contribution_table_requests.py, 7 new cases)
- test_upgrade_batch_is_never_replayed_on_an_ambiguous_failure
- test_a_decided_table_costs_no_header_read_on_the_next_render [legacy-upgraded, Image, given]
- test_a_failed_upgrade_is_not_retried_on_the_next_render
- test_a_different_table_on_the_same_tab_is_still_checked
- test_after_an_upgrade_the_real_reconcile_writes_five_cells

## Evidence
- `timeout 300 pipenv run python -m pytest tests/test_contribution_table_requests.py -q` -> 89 passed.
- Mutations (each restored by editing back, 0 "MUT" markers left):
  - drop retry_ambiguous=False + disable memo -> 6 failed (replay test, 3 decided cases,
    failed-not-retried, failure-then-render attempt count).
  - memo key without tableId -> test_a_different_table_on_the_same_tab_is_still_checked red.
- Full suite: 6255 passed, 0 failed, 0 skipped. basedpyright bot/: 0 errors. ruff: clean.
