# Evidence for jigsaws: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Attached evidence in a puzzle's image strip and overlay, an overlay Fit that takes in every piece, a "used" state that hides evidence in the Evidence view, and a separate Image column on target roll-ups.

**Architecture:** Frontend-only changes for the strip/picker and Fit. "Used" is one nullable DB column plus a pure rule worked out on the client from the board's solved state. The roll-up gains a fifth column; existing Tables are upgraded in place and, until upgraded, are written in their old layout through `reconcile_table`'s `rows_for_header` hook.

**Tech Stack:** Python 3.12 / Quart / discord.py / Google Sheets API (pytest); React + Mantine + react-query (vitest); MySQL/MariaDB migrations via `migrate.py`.

**Spec:** `docs/superpowers/specs/2026-12-19-evidence-jigsaw-design.md`

> **Amended 2026-12-19 (after Task 5 review):** the in-place upgrade inserts a whole sheet column, and the bot's column band (promote/demote) follows the Table's width — see the spec's "New and existing tables". Task 5 carries the band fix; Task 6 the whole-column upgrade.

## Global Constraints

- Branch work lands on **`staging`** (not `main`). Base: local `staging` (`3f3a6944` or later).
- Worktree bootstrap before any pytest: copy gitignored `config.json` and `google_secrets.json` from the main checkout `/home/russ/projects/puzzbot/` into the worktree root (else conftest dies, exit 4).
- Python tests: `timeout 300 pipenv run python -m pytest <target> -q > /tmp/test.log 2>&1`.
- Frontend tests: `cd frontend && timeout 300 npx vitest run <file> > /tmp/vitest.log 2>&1`; build gate `cd frontend && timeout 300 npm run build > /tmp/build.log 2>&1`.
- Before push: `pipenv run basedpyright bot/` (0 errors), `pipenv run ruff check bot tests`.
- Migration number **084**. Rule: migration → deploy → code. Must be valid on MySQL 8.0 (CI) and MariaDB (no `IF NOT EXISTS` on ADD COLUMN).
- User-facing copy: "Evidence from <source>", "Show used", "Image" (header), "image" (link text).
- Used evidence hides **only** in the Evidence view; strip, overlay picker and roll-ups are not filtered.
- No Discord command for "used".
- Never write five columns into a four-column roll-up Table.

## Review Focus

1. A piece both taken from and attached to the same puzzle (self-informs) — must appear once in the strip, not twice. → Task 1 test.
2. Overlay with no layers, or every layer hidden — Fit must equal today's fit exactly. → Task 2 test.
3. Toggling "used" must not trigger sheet refreshes (it changes nothing on any sheet). → Task 3 test.
4. A roll-up whose header is the mini/given layout (`key, Answer, Length, Notes`) must never be "upgraded". → Task 6 test.
5. Upgrade request fails (Sheets 4xx/5xx) — the refresh still writes the old 4-column layout, not 5. → Task 6 test.

---

### Task 1: Attached evidence in the image strip and overlay picker

**Files:**
- Modify: `frontend/src/lib/stripItems.ts` (`stripItems`)
- Modify: `frontend/src/lib/overlay/pickerImages.ts`
- Modify: `frontend/src/components/PuzzleImages.tsx` (`EvidenceThumb`, the `evidenceItems` memo)
- Test: `frontend/src/lib/stripItems.test.ts`, `frontend/src/lib/overlay/pickerImages.test.ts`

**Interfaces:**
- Produces: `stripItems(own, evidence, puzzleId)` keeps evidence with an image where `source_puzzle_id === puzzleId || target_puzzle_id === puzzleId`, each id once, ordered by `created_at`.
- Produces: `evidenceSourceLabel(item: EvidenceItem): string` exported from `frontend/src/lib/stripItems.ts` = `source_puzzle_name ?? source_sheet_name ?? source_region_name ?? "—"` (move `sourceLabel` out of `EvidencePanel.tsx` and import it there — same function, one home).
- Produces: `pickerImages(own, evidence, puzzleId: number)` — new third parameter. Label for an item whose `source_puzzle_id !== puzzleId`: `` `Evidence from ${evidenceSourceLabel(e)}` ``; otherwise today's `Evidence image N` (N counts only those).

- [ ] **Step 1: Failing tests** in `stripItems.test.ts`:
  - `"keeps evidence attached to this puzzle"`: evidence `{id:1, source_puzzle_id:9, target_puzzle_id:5, media_id:3}` → `stripItems([], ev, 5)` has one evidence item with id 1.
  - `"self-attached evidence appears once"`: `{id:2, source_puzzle_id:5, target_puzzle_id:5, media_id:4}` → exactly one item.
  - `"other puzzles' evidence stays out"`: `{source_puzzle_id:9, target_puzzle_id:8}` → none.
  - `"attached without an image stays out"`: `media_id: null` → none.
  - In `pickerImages.test.ts`: `"labels attached evidence by its source"` → items from source 5 and from source "Feeder Two" (id 9) with puzzleId 5 give labels `["Evidence image 1", "Evidence from Feeder Two"]` in created order.
- [ ] **Step 2: Run** both test files; expect the new tests FAIL.
- [ ] **Step 3: Implement** the filter change and labels; update the `pickerImages` call in `PuzzleImages.tsx:232` to pass `puzzleId`. In `EvidenceThumb`, an attached piece (source ≠ this puzzle) gets tooltip/title `Evidence from <source>` and **no remove (×) button** (plan's call: deleting from the target's strip would delete another puzzle's evidence); a piece taken from here keeps today's controls.
- [ ] **Step 4: Run** both files; PASS. Run `npx vitest run src/components` for strip/overlay component tests; PASS.
- [ ] **Step 5: Commit** `feat(images): a puzzle's strip and overlay include evidence attached to it`

### Task 2: Overlay Fit takes in every visible piece

**Files:**
- Modify: `frontend/src/lib/overlay/geometry.ts` (`fitView`)
- Modify: `frontend/src/components/overlay/OverlayEditor.tsx:125-145` (both callers)
- Test: `frontend/src/lib/overlay/geometry.test.ts`

**Interfaces:**
- Produces: `fitView(bg: Background, frameW: number, frameH: number, layers: Layer[] = []): ViewTransform` — fits the union of the framed background rect `{x:-FRAME*bg.w, y:-FRAME*bg.h, w:bg.w*(1+2*FRAME), h:bg.h*(1+2*FRAME)}` and `layerBounds(l)` of each `l.visible` layer, centred on that union.

- [ ] **Step 1: Failing tests:**
  - `"fit with no layers is unchanged"`: `fitView(bg, W, H, [])` deep-equals today's result for `bg={w:1000,h:500}`, `W=800,H=600` (compute expected: scale `min(800/1500, 600/750)=0.5333…`, offset x `400-500*s`, y `300-250*s`).
  - `"hidden layers do not widen the fit"`: a layer at `cx:5000` with `visible:false` → same as no layers.
  - `"a layer beyond the frame widens the fit"`: visible layer with bounds reaching x=3000 → `scale` smaller than the no-layer scale, and the layer's right edge maps inside `W`.
- [ ] **Step 2: Run**; new tests FAIL (the third).
- [ ] **Step 3: Implement**; pass `stateRef.current.scene.layers` in `fit()` and `state.scene.layers` in the once-per-background effect (do **not** add layers to that effect's deps — it must still fit once per background).
- [ ] **Step 4: Run** `geometry.test.ts` and `src/components/overlay`; PASS.
- [ ] **Step 5: Commit** `feat(overlay): Fit takes in every visible piece, not just the background`

### Task 3: Store and route for "used"

**Files:**
- Create: `migrations/084_evidence_used.sql`
- Modify: `bot/store/evidence_data.py` (`EvidenceData`)
- Modify: `bot/web/data.py:~1172` (evidence payload)
- Modify: `bot/web/actions.py` (`update_evidence`, PATCH `/evidence/<int:item_id>`)
- Modify: `bot/store/mysqldb.py` (evidence DAO, next to `update_media`)
- Test: `tests/test_add_evidence_web.py` (or the existing PATCH test file — find with `grep -ln "evidence/.*PATCH\|update_evidence" tests`), plus a migration/store test following `tests/test_subpuzzle_rollups_migration.py`'s pattern

**Interfaces:**
- Produces: column `evidence_items.used TINYINT(1) NULL DEFAULT NULL` (after `media_id`). NULL = follow default, 1 = marked used, 0 = marked not used.
- Produces: `EvidenceData.used: Optional[bool] = None`.
- Produces: `MySQLEvidenceDb.set_used(item_id: int, used: Optional[bool]) -> Optional[EvidenceData]` (same shape as `update_media`).
- Produces: evidence payload key `"used": true | false | null`; PATCH body accepts key `used` with `true|false|null`; any other value → 400 `{"error": "bad_used"}`. Response adds `"used"`.

- [ ] **Step 1: Write the migration** in 083's header style: purpose, spec link, the three meanings, "fails loudly on a second apply", PRE-FLIGHT `SHOW COLUMNS FROM evidence_items LIKE 'used';` expect 0 rows, POST-CHECK `SELECT COUNT(*) FROM evidence_items WHERE used IS NOT NULL;` expect 0. Body: `ALTER TABLE \`evidence_items\` ADD COLUMN \`used\` TINYINT(1) NULL DEFAULT NULL AFTER \`media_id\`;`
- [ ] **Step 2: Apply** to `puzzlebot_test`: `pipenv run python migrate.py migrate`; confirm 084 applied.
- [ ] **Step 3: Failing tests:**
  - store round-trip: `set_used(id, True)` → `get_by_id(id).used is True`; `False` → `False`; `None` → `None`. Assert `True` and `False` read back differently (two values, not one).
  - route: PATCH `{"used": true}` → 200, body `used` true, `EvidenceJsonDb.set_used` called with `(id, True)`; `{"used": null}` → called with `(id, None)`; `{"used": "yes"}` → 400 `bad_used`.
  - route: a used-only PATCH does **not** call `refresh_target_for_puzzle`, `refresh_evidence_safe` or `refresh_pins_for_puzzles`, but does call `_notify_board` (patch targets in `bot.web.actions`).
  - payload: `data.py` serializer includes `"used"`.
- [ ] **Step 4: Run**; FAIL.
- [ ] **Step 5: Implement.** In `update_evidence`, handle `"used" in body` before the refresh block; skip the sheet/pin refreshes when `used` is the only key in the body. Keep the unconditional `_notify_board`.
- [ ] **Step 6: Run** the touched test files plus `tests/test_evidence_*`; PASS. `basedpyright bot/` 0 errors.
- [ ] **Step 7: Commit** `feat(evidence): store a used marking per item (migration 084)`

### Task 4: "Used" in the Evidence view

**Files:**
- Create: `frontend/src/lib/evidenceUsed.ts`, `frontend/src/lib/evidenceUsed.test.ts`
- Modify: `frontend/src/types.ts` (`EvidenceItem`), `frontend/src/api.ts` (new hook next to `useUpdateEvidence`), `frontend/src/components/EvidencePanel.tsx`

**Interfaces:**
- Consumes: Task 3's payload/PATCH.
- Produces: `EvidenceItem.used: boolean | null`.
- Produces: `isEvidenceUsed(item: EvidenceItem, solvedIds: ReadonlySet<number>): boolean` = `item.used ?? (item.target_puzzle_id != null && solvedIds.has(item.target_puzzle_id))`.
- Produces: `useSetEvidenceUsed(huntUid)` mutation `({itemId, used}: {itemId: number; used: boolean | null})` → PATCH `{used}`; **optimistic**: `onMutate` writes `used` into the `["evidence", huntUid]` cache, `onError` rolls back and calls `notifyError`, `onSettled` invalidates.

- [ ] **Step 1: Failing tests** in `evidenceUsed.test.ts` — the spec's four examples:
  - unmarked, target 5 solved → true; target 5 unsolved → false.
  - `used:false`, target 5 solved → false.
  - `used:true`, no target → true; `used:null`, no target → false.
- [ ] **Step 2: Run**; FAIL. **Step 3: Implement** `isEvidenceUsed`; **Step 4: Run**; PASS.
- [ ] **Step 5: Evidence view.** Build `solvedIds` from `detail`'s puzzles (the same source `puzzlesById`/`evidenceTargetOptions` use in `lib/boardPuzzles`). Filter used rows out unless a "Show used" switch (Mantine `Switch`, label `Show used`, default off, local state) is on; shown used rows are dimmed (`opacity: 0.55`). Each row gets a toggle (`ActionIcon`, `aria-label` "Mark used"/"Mark not used" by current state) that calls `useSetEvidenceUsed` with `!isEvidenceUsed(row)`; a row whose `used !== null` also offers "Follow puzzle solved" (sets `null`) — a small menu or a second icon, builder's call.
- [ ] **Step 6: Component test** (extend the existing EvidencePanel test file if present, else create `EvidencePanel.used.test.tsx` with the repo's existing render helpers): a used row is hidden by default, visible after toggling "Show used"; clicking "Mark used" on an unsolved-target row calls the PATCH with `{used: true}` and the row disappears without waiting for the refetch.
- [ ] **Step 7: Run** vitest for the panel + `npm run build`; PASS.
- [ ] **Step 8: Commit** `feat(evidence): mark evidence used; used rows hide in the Evidence view`

### Task 5: Image column in contribution rows (new Tables)

**Files:**
- Modify: `bot/core/contribution.py` (`contribution_rows`)
- Modify: `bot/core/puzzle_service.py:~1475` (evidence dicts), `bot/core/puzzle_service.py:224` (`evidence_cell_content` stays; add a sibling)
- Modify: `bot/cogs/puzzles_gsheet.py:1627` (`CONTRIBUTION_HEADER`), `render_contribution` (~2828)
- Test: `tests/test_contribution.py`, `tests/test_contribution_table_requests.py`

**Interfaces:**
- Produces: `evidence_image_url(item) -> str` in `puzzle_service.py` = `f"{base}/api/media/{media_id}"` or `""` (no media or no `web_frontend_url`); `evidence_cell_content` reuses it.
- Produces: evidence dicts gain `"note": str` and `"image_url": str` (keep `"content"` for the old layout).
- Produces: `contribution_rows(tag_group_id, members, evidence, link_for=None, image_column: bool = True)`. With `image_column=True` every row has 5 cells: evidence rows `[key, name, "Information", e["note"], Link("image", url) if url else ""]`, all others `""` in position 4. With `False`, today's 4-cell rows (`e["content"]`), unchanged.
- Produces: `GoogleSheets.CONTRIBUTION_HEADER = ["key", "Source", "Type", "Content", "Image"]`; `GoogleSheets.LEGACY_CONTRIBUTION_HEADER = ["key", "Source", "Type", "Content"]`.
- Produces: `contribution_has_image(header: list[str]) -> bool` in `bot/core/contribution.py` — true when `"Image"` is the cell right after `"Content"`.

- [ ] **Step 1: Failing tests** (`test_contribution.py`):
  - evidence with note "is blue" and url → row `[..., "is blue", Link("image", url)]`.
  - evidence without image → `[..., "near water", ""]`.
  - a feeds row and a none row have `""` at index 4 and length 5.
  - `image_column=False` → existing expectations, byte-for-byte (keep the current tests passing under that flag).
  - `contribution_has_image(["key","Source","Type","Content","Image","Theory"])` true; `["key","Source","Type","Content","Theory"]` false; `["key","Answer","Length","Notes"]` false.
- [ ] **Step 2: Run**; FAIL.
- [ ] **Step 3: Implement.** In `render_contribution`, pass `data_col_count=len(CONTRIBUTION_HEADER)` and `rows_for_header=lambda h: None if contribution_has_image(h) else (contribution_rows(..., image_column=False), 4)`. Mirror `feeders_layout` at `puzzle_service.py:~6915`.
- [ ] **Step 4: Update `test_contribution_table_requests.py`** where it pins the 4-name header: the header is now 5 names. Stated reason in the commit body: new Tables carry the Image column by design; the assertion stays an exact list match.
- [ ] **Step 5: Run** `tests/test_contribution.py tests/test_contribution_table_requests.py tests/test_reconcile.py tests/test_refresh_meta.py tests/test_evidence_informs.py`; PASS. Mutation check: make the legacy branch return 5 cells → the 4-column test goes red; restore.
- [ ] **Step 6: Commit** `feat(rollup): evidence note and image link in separate columns`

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

### Task 7: The Image column appears only once a roll-up has an image (amendment, 2026-12-19)

**Files:** `bot/cogs/puzzles_gsheet.py` (`_own_table_header`, `_upgrade_contribution_image_column`, `render_contribution`), tests in `tests/test_contribution_table_requests.py` and the files Task 5 changed, `docs/hand-tests/2026-12-19-rollup-image-column.md`.

**Rule (spec "When a roll-up gets the column"):** created at 4 columns; upgraded on the first render whose evidence includes an item with a non-empty `image_url`; never removed.

- [ ] Creation and promote use the 4-column legacy header again for non-mini targets (`_own_table_header`); promote opens 4. The 5-name header is only reached by upgrade.
- [ ] `_upgrade_contribution_image_column(..., has_image: bool)`: with `has_image` False it returns False, sends nothing, does no header read and does **not** record the memo (the next render with an image must still upgrade). `render_contribution` passes `any(e.get("image_url") for e in evidence)`.
- [ ] Tests: new target → 4-column Table; legacy Table + evidence without image → no read, no batch, 4-cell rows; same Table, next render with an image → upgrade sent, 5-cell rows; an upgraded Table whose image is later removed keeps 5 cells (Image blank); promote of a non-mini target opens 4; demote still reads the real width. Restate Task 5's changed tests whose expectations move back to 4 with the reason (creation width reverted by the user's rule).
- [ ] Hand-test: setup gains "a target with no image evidence stays 4 columns" before check 1; check 5 becomes "a brand-new target's roll-up is created with 4 columns; attaching an image evidence adds Image".
- [ ] Commit `feat(rollup): the Image column appears only once a roll-up has an image to show`

### Final verification

- [ ] `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` (AGENTS.md form); 0 failed, skipped count unchanged from staging.
- [ ] `cd frontend && timeout 300 npx vitest run > /tmp/vitest.log 2>&1` and `npm run build`; PASS, skipped count unchanged.
- [ ] `pipenv run basedpyright bot/` 0 errors; `pipenv run ruff check bot tests` clean.
- [ ] Pre-flight 084 on test and live (`SHOW COLUMNS FROM evidence_items LIKE 'used';` → 0 rows) — hand to the user (Plesk, per memory); push to staging only after.
- [ ] Merge to `staging`; the push deploys to test; run the hand-test script.
