# Task 5 report

Status: DONE (commit 04fd2ef2).

## Implemented
- bot/core/contribution.py: `contribution_has_image(header)`; `contribution_rows(..., image_column=True)`: 5 cells (evidence: note + Link("image", url) or ""; other rows "" at index 4); False = old 4-cell rows with e["content"].
- bot/core/puzzle_service.py: `evidence_image_url(item)`; `evidence_cell_content` reuses it; evidence dicts gain "note" and "image_url" ("content" kept).
- bot/cogs/puzzles_gsheet.py: `CONTRIBUTION_HEADER` = 5 names, `LEGACY_CONTRIBUTION_HEADER` = 4 names; `render_contribution` passes `rows_for_header` (None when header has Image, else 4-cell rows, width 4); data_col_count = len(CONTRIBUTION_HEADER).

## TDD
RED: new tests in tests/test_contribution.py first; `pytest tests/test_contribution.py` -> collection ERROR (ImportError contribution_has_image). Then implemented; gsheet/service tests were added after the implementation (so no separate RED for those, but the mutation below proves the legacy test).
GREEN: `pytest test_contribution, test_contribution_table_requests, test_reconcile, test_refresh_meta, test_evidence_informs` -> 217 passed (then 76 in table_requests file after adding the legacy test).

## Mutation
In render_contribution legacy_layout changed image_column=False -> True: test_render_contribution_legacy_table_keeps_four_cell_rows FAILED (1 failed, 75 passed). Restored.

## CONTRIBUTION_HEADER audit (bot/)
- puzzles_gsheet.py `_own_table_header` (non-mini returns it; mini returns GIVEN_TABLE_HEADER): feeds table creation / compact layout / promote paths -> new tables get 5 cols, intended.
- `_contribution_table_requests`: header default; width = len(header). Intended.
- `render_contribution` data_col_count: len(). Intended.
- No hardcoded 4 tied to it: header band width is HEADER_LAST_COL (independent); GIVEN_TABLE_BOT_COLS is the mini's own table. No NEEDS_CONTEXT.

## Existing tests changed (reasons in commit body)
test_contribution_table_requests (header 4->5, rows/cols, fake reconcile gains rows_for_header), test_hidden_group_upkeep (rows now note + ""), test_given_mini_tables (non-mini header 5 names), test_refresh_meta (dict gains note/image_url), test_contribution (legacy tests via image_column=False wrapper). Assertions stay exact.

## Verification
Full suite 6235 passed (6228 + 7 new... incl. new tests), basedpyright 0 errors, ruff clean.

## Concerns
- test_given_mini_tables::test_a_puzzle_that_is_not_a_mini_keeps_the_four_column_table now asserts 5 columns; its name is stale. Not renamed (needs user clearance).
- Existing 4-col Tables only render under the legacy layout via rows_for_header; reconcile_table's other data_col_count-based work (grey_below, hidden column) uses data_col_count returned by chosen (4) for legacy.
- Docstring at top of bot/core/contribution.py still describes 4-column rows; not updated.

## Fix round 1 (Critical: band width)
Changed: promote (both paths) opens len(_own_table_header(puzzle)) columns (5 non-mini, 4 mini); compact header cut source/Table range follow w. Demote (both paths) deletes `_band_width_of` columns: 5 only if the Table's header row (read A{row}:F{row}, tab title from the sheet_list snapshot) has Image right after Content, else 4; any read failure/missing Table -> 4. New helpers `_own_table`, `_band_width_of`, `_own_band_width`; `_own_table_present` reuses `_own_table`. CONTRIBUTION_WIDTH (4) kept as the legacy/safe width (name now slightly loose, not renamed). Other users audited: _tab_layout keys on labels, not width; HEADER_LAST_COL independent. Docstrings in contribution.py fixed.
Tests: compact promote 5 / mini compact 4; compact demote 5 (Image), 4 (legacy), 4 (unreadable/empty); full-tab demote same three; call-volume budget updated (one extra header read on demote). Mutation: demote always 4 -> test_demote_removes_five_columns_when_the_table_has_image FAILED; restored.
Results: full suite 6242 passed; basedpyright 0 errors; ruff clean. Commit in git log (fix(rollup): the bot's column band follows the Table width).
