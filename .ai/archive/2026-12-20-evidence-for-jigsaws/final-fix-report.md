# Final whole-branch review: fix report

Commits (on top of 408a0302):
- bc5a4516 fix(rollup): compact targets upgrade from the top row; Image only for shown rows (items 1, 2, 4, 5, 6 + spec + hand-test)
- e14f20ea test(evidence): browser tests for used rows and attached pieces; empty-state copy (items 3, 7)

## Item 1 (Critical): compact upgrade tore the solver grid

Change: `_upgrade_contribution_image_column` (bot/cogs/puzzles_gsheet.py) computes
`compact = self._header_geometry(puzzle, page_id).layout == HEADER_COMPACT` (the codebase's
existing per-tab check, also used by promote/demote paths) and sends the insertRange from
`startRowIndex = 0 if compact else header_row`. Header cell and updateTable unchanged.
Docstring explains both cases.

Compact geometry claim verified (no bot cell at col >= key_col+4 in rows 0..header_row-1):
- `sheet_layout.COMPACT_GEOMETRY = HeaderGeometry("compact", "A1", "A2", None, "A3", 0, 3, 1, False)`:
  title/status/feeds at A1:A3, progress None, band_rows 3, band_cols 1, grey_whole_rows False.
- `_compact_header_requests`: `_tab_format_requests(label_col=offset)` (grey range limited to
  `label_col..label_col+band_cols` = one column since grey_whole_rows is False; font repeatCell is
  format-only), `_header_border_request` (cols offset..offset+band_cols = one column),
  `_title_request`/`_status_cell_request`/`header_links_request` each write one cell at
  `get_column(geom.*_a1) + offset` = column `offset`.
- `_promote_compact`: header cut to `TARGET_HEADER_SHIFT` (=1), so the header is at column 1 (B);
  `COMPACT_TABLE_ROW = 4` (older compact tabs: 3); row 3 is a blank spacer.
- So in rows 0..header_row-1 the bot writes only at column 1; key_col+4 = 4. Nothing to move.
- `_demote_compact` with w=5: `_header_cut(page_id, shift=1, w=5)` then deleteDimension 0..5. After a
  row-0 insert, column 5 rows 0..2 is the old column 4 (blank: promote's cut emptied it), so the cut
  lands on blank cells and the delete restores the pre-promote layout.

Tests (tests/test_contribution_table_requests.py):
- `test_compact_upgrade_inserts_from_the_top_row`: startRowIndex 0, header cell still at COMPACT_TABLE_ROW.
- `test_full_upgrade_inserts_from_the_tables_header_row`: startRowIndex == 3 (header_row).
- `test_a_compact_upgrade_then_demote_leaves_the_solver_grid_where_it_was`: a `_FakeGrid` replays the
  real `_promote_compact` -> `_upgrade_contribution_image_column` -> `_demote_compact` batches
  (insertDimension, insertRange, cutPaste, deleteDimension, updateCells, add/updateTable). Solver
  B1 -> F1 -> G1 -> B1, D3 -> H3 -> I3 -> D3, B10 -> F10 -> G10 -> B10; header A1:A3 -> B1:B3 -> A1:A3;
  final grid equals the starting grid exactly.

Mutation: compact branch set to header_row -> `test_compact_upgrade_inserts_from_the_top_row` and the
promote/upgrade/demote simulation both red; restored by editing back.

Docs: spec "New and existing tables" now states the full/compact split and why, plus a compact
example (F1 -> G1, restored on demote). Hand-test gains a compact setup (C1-C3) and checks 8-10
(upgrade moves top-row solver text too; demote restores it; non-member image evidence moves nothing);
checks 8 and 9 marked as first-priority with 1 and 2.

## Item 2 (Important): has_image from rendered rows

Change: `render_contribution` builds `rows` first, then
`has_image = any(len(r) > 4 and isinstance(r[4], Link) and r[4].text and r[4].uri for r in rows)`,
then calls the upgrade. Upgrade docstring updated.

Test: `test_image_evidence_with_no_rendered_row_does_not_upgrade` (source 7 not a member): no header
read, no insertRange, 4-cell row writes only.

Mutation: has_image from input evidence -> that test red; restored.

## Item 3 (Minor): Evidence view empty-state copy

Change (frontend/src/components/EvidencePanel.tsx): the filter memo split into `matching` (source,
target, text filters) and `filtered` (= matching minus used when Show used is off). Empty state:
`matching.length > 0` -> "Every clue is used. Switch on Show used to see them."; otherwise the
pre-branch copy ("No clues logged yet. Use !clue or !clues in any puzzle channel.").

Note on the ruling: at 3f3a6944 a filter-with-no-matches showed that same "No clues logged yet"
text (there was no separate filter message), so "keep the pre-branch copy for filter-only" and
"'No clues logged yet' only when there are no items" cannot both hold. I kept the pre-branch copy
for the filter-only case (no new copy invented). Also, "every clue is used" is shown only when the
used items are ones the current filters let through (so Show used would actually reveal them), a
stricter form of "at least one hidden item is used".

Tests: two vitest cases in EvidencePanel.used.test.tsx (all used -> new copy; none -> No clues logged
yet), and an e2e case (mark the two open rows used -> new copy).

## Items 4-6 (Minor)

- 4: `_band_width_of` comment: "A..F: the bot's Tables always start at column A (the hidden key column)."
- 5: `EvidenceData.import_dict`: `used` coercion moved above the created_at comment.
- 6: `promote_tab_to_target` docstring: solver grid "rides clear to the right of the bot's band
  (whose width follows the Table)" — no column letter.

## Item 7: Playwright test for the Evidence view

Files: frontend/e2e/evidence-used.e2e.ts (new), frontend/e2e/fakeApi.ts.
Fake: `EVIDENCE` (4001 RED CLUE -> The Big Top (solved), 4002 BLUE CLUE -> The Midway (open),
4003 GREEN CLUE -> The Big Top, 4004 PIECE with an image, Cotton Candy Colours -> The Midway);
GET /api/evidence returns the current state; PATCH /api/evidence/<id> (used only; true/false/null,
else 400 bad_used) stores it and returns `{id, target_puzzle_id, note, media_id, used}` like
update_evidence; it is a new RouteKey "evidence" in PUSHES_BOARD, so the fake sends the board event
as the server's unconditional `_notify_board` does, and the refetch returns the updated item.
Tests (6): (a) used row hidden, Show used shows it at opacity 0.55; (b) Mark used with the PATCH
held: row gone before the reply, still gone after reply + refetch, server state used=true;
(c) Mark not used under Show used, then switch off: row stays, unmarked solved row still hides;
empty-state copy; (d) The Midway's strip: the attached PIECE is titled "Evidence from Cotton Candy
Colours" and there is no "Delete evidence" button; contrast: in Cotton Candy Colours' own strip the
same piece has the button and no "Evidence from" title. No sleeps, no retries.
Browser: the cached chromium-1228 in ~/.cache/ms-playwright (as the config pins); nothing downloaded.
Mutation: `attached = false` in PuzzleImages.tsx -> (d) red; restored (no diff).

## Verification (all foreground)

- `timeout 600 pipenv run python -m pytest tests/ -q` -> 6263 passed (6259 + 4 new).
- `pipenv run basedpyright bot/` -> 0 errors, 0 warnings, 0 notes.
- `pipenv run ruff check bot tests` -> All checks passed.
- `npx vitest run` -> 86 files, 1121 tests passed, none skipped.
- `npm run build` -> exit 0. `npx tsc -p e2e --noEmit` -> exit 0.
- `npx playwright test e2e/evidence-used.e2e.ts --trace off` -> 6 passed.
- `npx playwright test --trace off` (whole e2e suite) -> 65 passed.

## Concerns

- Item 3 ruling conflict described above (filter-only case keeps the pre-branch "No clues logged
  yet" text).
- The compact upgrade/demote round trip is verified against a fake grid only; live Sheets
  behaviour is hand-test checks 8 and 9 (not yet run).
