### Task 6: Types and the mirrored count

**Files:**
- Modify: `frontend/src/types.ts` (`GivenAnswer.placed_on?: number[]`; the mini puzzle type gains `given_expected?: number | null`, `given_expected_confirmed?: boolean`), `frontend/src/lib/matching.ts`, `frontend/src/lib/matching.test.ts`, `frontend/src/api.ts` (the three hooks' cache writes keep `placed_on` when the server returns it)

**Interfaces:**
- Produces: `givenCount(mini: Puzzle, givenAnswers: GivenAnswer[]): MetaCount` in `matching.ts` (`groupId` is the mini's puzzle id; `pending` 0), with the same four cases and values as `tests/test_given_matching.py`.
- No component changes: the drawer section from stage 1 is untouched, and still works when `placed_on` is present.

- [ ] **Step 1: Write the failing tests** (the Python cases, in TypeScript).
- [ ] **Step 2: Run, expect failures.** `npx vitest run src/lib/matching.test.ts` in `frontend/`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: `npm test` and `npm run build`; both clean; skipped count unchanged (0).**
- [ ] **Step 5: Commit** (`feat(dashboard): types and the count for given answers placed on a mini`)

---

