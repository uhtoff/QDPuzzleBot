### Task 6: Upgrade existing roll-ups in place, plus the hand-test

**Files:**
- Modify: `bot/cogs/puzzles_gsheet.py` (new method, called from `render_contribution` after `_ensure_contribution_table`)
- Create: `docs/hand-tests/2026-12-19-rollup-image-column.md` (tracked)
- Test: `tests/test_contribution_table_requests.py`

**Interfaces:**
- Consumes: `contribution_has_image`, `CONTRIBUTION_HEADER`, `LEGACY_CONTRIBUTION_HEADER` (Task 5); `select_table`, `contribution_table_name`.
- Produces: `async def _upgrade_contribution_image_column(self, puzzle, spreadsheet_id, snapshot) -> bool` — True if it sent an upgrade. Returns False, sending nothing, unless the Table's header row starts with exactly `LEGACY_CONTRIBUTION_HEADER` and `contribution_has_image` is false. When upgrading, one `batch_update` with, in order: `insertRange` of ONE column (`startColumnIndex = key_col+4`, `endColumnIndex = key_col+5`) from the Table's header row to the **bottom of the sheet** (`startRowIndex = header_row`, `endRowIndex = the tab's gridProperties.rowCount`), `shiftDimension: "COLUMNS"` — so everything solvers own beside and below the roll-up moves as one block, while the bot's frozen header rows above the Table (solution at J1, feeds links at J3, header band to Q, all at fixed positions the bot writes) stay put. Never the Table's rows only (tears the solver grid), never a whole sheet column (shifts the bot header). (Controller ruling 2026-12-19, after the whole-column decision.) an `updateCells` writing `"Image"` at `(header_row, key_col+4)` in the header style the header row uses; an `updateTable` widening the Table's range by one column if Sheets did not (the live check settles whether it is needed — keep it unless the check shows it errors). Any exception: log with `logger.exception`, return False; the render goes on (and `rows_for_header` writes 4 columns, because the header still reads legacy).
- When `snapshot` is None (Table just created/promoted), skip — a just-created Table already has the new header.

- [ ] **Step 1: Failing tests** (fake Sheets, the file's existing harness):
  - legacy header `["key","Source","Type","Content","Theory"]` at row 4 → requests are one `insertRange` at columns `key_col+4..key_col+5`, rows `header_row..rowCount` (the fake tab's rowCount, e.g. 1000), `shiftDimension "COLUMNS"`, then the header cell `"Image"`; assert no `insertDimension` is sent and rows above `header_row` are not in the range.
  - header already has Image → no request.
  - given header `["key","Answer","Length","Notes"]` → no request.
  - batch_update raises → method returns False, no exception, and the following reconcile writes 4-cell rows (assert the written row width).
- [ ] **Step 2: Run**; FAIL. **Step 3: Implement.** **Step 4: Run** the requests + reconcile test files; PASS. Mutation: shift the insert index by one → first test red; restore.
- [ ] **Step 5: Hand-test script** at `docs/hand-tests/2026-12-19-rollup-image-column.md`, marked "not yet run". Setup on **test** (puzzbot.com, staging deploy): a target puzzle with an existing 4-column roll-up; add a solver column "Theory" inside the Table with text on two rows; log two pieces of evidence attached to it, one with an image. Checks, in order (first two rest on behaviour the suite only fakes):
  1. Trigger a refresh (edit an evidence note) → the Table shows key | Source | Type | Content | Image | Theory; each Theory text is still on its own row; solver work right of the Table (put some beside and well below the Table first) has all moved one column right together, and the bot header rows 1-3 (title, solution, feeds links) are exactly where they were and still update on a solve.
  2. The Table's filter/banding covers the Image column (it is inside the Table, not beside it).
  3. The image row's Image cell reads "image" and opens the image; the other row's Image cell is blank; Content holds only the note.
  4. A second refresh changes nothing (no second insert).
  5. A brand-new target's roll-up is created with the Image column.
  6. Dashboard: evidence attached to the target appears on its strip and in its overlay picker as "Evidence from <source>".
  7. Evidence view: solve the target → its pieces hide; "Show used" shows them dimmed; "Mark not used" brings one back while solved.
  If check 1 or 2 fails: stop, report, and fall back to new-tables-only (drop the upgrade call) — the user agreed to this fallback.
- [ ] **Step 6: Commit** `feat(rollup): upgrade existing roll-ups with the Image column in place`

### Final verification

- [ ] `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` (AGENTS.md form); 0 failed, skipped count unchanged from staging.
- [ ] `cd frontend && timeout 300 npx vitest run > /tmp/vitest.log 2>&1` and `npm run build`; PASS, skipped count unchanged.
- [ ] `pipenv run basedpyright bot/` 0 errors; `pipenv run ruff check bot tests` clean.
- [ ] Pre-flight 084 on test and live (`SHOW COLUMNS FROM evidence_items LIKE 'used';` → 0 rows) — hand to the user (Plesk, per memory); push to staging only after.
- [ ] Merge to `staging`; the push deploys to test; run the hand-test script.
