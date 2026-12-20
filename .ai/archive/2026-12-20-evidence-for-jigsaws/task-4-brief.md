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

