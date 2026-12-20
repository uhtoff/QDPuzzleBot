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

