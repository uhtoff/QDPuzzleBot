# Task 7 report: the Image column appears only once a roll-up has an image

Status: DONE. Commit 408a0302 (not pushed). Builds on 28b739b3 + bd2d828d.

## Implemented (bot/cogs/puzzles_gsheet.py)
- `_own_table_header`: non-mini targets -> LEGACY_CONTRIBUTION_HEADER (4). Mini unchanged.
- `_contribution_table_requests` default header -> LEGACY_CONTRIBUTION_HEADER. So creation,
  promote (opens len(_own_table_header)) and the self-heal addTable are all 4 columns.
  CONTRIBUTION_HEADER is reached only by the upgrade. No renames.
- `_upgrade_contribution_image_column(puzzle, spreadsheet_id, snapshot, has_image: bool)`:
  `if not has_image ...: return False` before any read or memo access, so a no-image render
  never records the Table as decided. Memo still records: non-legacy header, upgrade sent,
  upgrade failed.
- `render_contribution` passes `any(e.get("image_url") for e in evidence)`.
- Demote/band logic (Task 5) unchanged: still reads the real Table width.
- LEGACY header comment updated to the new rule.
- Hand-test (docs/hand-tests/2026-12-19-rollup-image-column.md): setup now logs a text-only
  evidence first and confirms the roll-up stays 4 columns, then an image evidence; check 4
  adds "remove the image -> column stays"; check 5 is "new target is 4 columns; attaching an
  image evidence adds Image". Still "not yet run".

## Tests
New (tests/test_contribution_table_requests.py):
- test_a_new_target_roll_up_is_created_with_four_columns
- test_upgrade_without_an_image_reads_nothing_sends_nothing_and_is_not_memoised (then
  has_image=True on the same cog upgrades)
- test_a_legacy_roll_up_without_an_image_stays_four_columns_then_upgrades_on_one (real
  reconcile: text evidence -> 0 header reads, no insertRange, 4-cell row; then image
  evidence -> one insertRange at col 4, 5-cell row)
- test_an_upgraded_roll_up_keeps_five_cells_once_the_image_is_removed (5 cells, Image "")
Changed Task 5 tests, back to 4 (creation width reverted by the user's rule, exact asserts):
- test_add_contribution_table_covers_header_and_hides_key_col (0..4, four names)
- test_compact_header::test_compact_promote_is_one_atomic_batch_moving_only_the_three_cells
  (clear 0..4, cut 4..5, insert 0..4, Table 0..4)
- test_tab_geometry_probe::test_promote_on_a_plain_tab_inserts_exactly_once (opens 4)
- test_given_mini_tables::test_a_puzzle_that_is_not_a_mini_keeps_the_four_column_table
Task 6 tests: calls pass has_image=True; render-order test now supplies image evidence and
asserts has_image=True reaches the upgrade. Demote-width tests unchanged and passing.

## TDD
- RED: `timeout 300 pipenv run python -m pytest tests/test_contribution_table_requests.py -q`
  -> 15 failed (unexpected kwarg has_image / 5-col creation). The image-removed test passed
  already (rows_for_header covers it; kept as a guard).
- One harness fix during GREEN: my fake flipped to "upgraded" on any updateTable, which the
  reconcile's own resize also sends; now it flips only on the COLUMNS insertRange.
- GREEN: 4 touched files -> 188 passed.
- Mutation: remove `not has_image or` from the gate -> 2 red (the no-image test and the
  no-image-then-image render test); restored, 0 MUT markers.

## Gates
- Full suite: 6259 passed, 0 failed, 0 skipped. basedpyright bot/: 0 errors. ruff: clean.
- Frontend not touched, not run.

## Concerns
- has_image is `any(e.get("image_url"))` over all evidence passed to the render (the
  target's roll-up evidence), matching the brief. If an image evidence row were filtered out
  of the rows by contribution_rows, the column would still be added; I did not find a path
  where that happens, but did not prove it.
- Live Sheets behaviour of the insert is still settled only by hand-test checks 1-2.
