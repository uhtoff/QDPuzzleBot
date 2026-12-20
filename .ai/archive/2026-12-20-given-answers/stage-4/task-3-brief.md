### Task 3: Hooks

**Files:**
- Modify: `frontend/src/api.ts`, `frontend/src/api.test.ts`

**Interfaces:**
- `withGivenState<G>(board: G[], puzzleId: number, given: GivenAnswer[], minis?: { id: number; given_expected: number | null; given_expected_confirmed: boolean }[]): G[]` (exported): `withGivenSet` plus, when `minis` is given, each matching entry of that puzzle's `mini_puzzles` gets its two fields.
- `placeGivenOptions(qc, uid)` / `usePlaceGiven(uid)`: variables `{ puzzleId, op: GivenOp /* place | remove | clear */, shown: GivenAnswer[] }` → `POST /api/puzzles/${puzzleId}/given/${answerId}/placement` with `{mini_id, mode}` (`remove` → mode `remove`; `clear` → `{mode: "clear"}`).
- `givenFeedsNothingOptions` / `useGivenFeedsNothing(uid)`: `{ puzzleId, answerId, on, shown }` → `POST .../given/${answerId}/feeds_nothing` `{on}`.
- `setGivenExpectedOptions` / `useSetGivenExpected(uid)`: `{ parentId, miniId, count, guess }` → `POST /api/puzzles/${miniId}/given_expected`; optimistic on the mini's two fields; `onSuccess` writes the returned pair.
- `useRebuildGivenMatching(uid)`: `{ puzzleId }` → the Task 1 route; no optimistic state; resolves to `{ ok, problems }`.
- All three optimistic hooks: `cancelQueries` → snapshot → write `shown` → on success write the server's `given_answers` and `minis` (`withGivenState`) → on error restore and toast → on settle invalidate. Built on (or beside) `givenOptions`; the stage 1 hooks are unchanged.
- `friendlyError`: `bad_mini` "That mini is no longer part of this puzzle — refresh and try again."; `bad_mode` and `bad_request` "That request wasn't understood — refresh and try again."; `not_a_mini` "That is not a mini."; `no_given_answers` "This puzzle has no given answers."; `bad_count` uses `d.max` when present ("The number must be between 1 and 200.") and keeps today's sentence when absent.

- [ ] **Step 1: Failing tests** in `api.test.ts`, calling the `*Options` factories with a real `QueryClient` as the stage 1 tests do: the cache shows `shown` before the request resolves; the server's list and the minis' expected counts replace it; a failure restores the list and toasts once; two placements in flight both end in the cache (Review Focus 4); `withGivenState` leaves other puzzles and other minis alone (two puzzles, two minis); each `friendlyError` line, and `bad_count` with and without `max`.
- [ ] **Step 2: Run, expect failures. Step 3: Implement. Step 4: `npm test`, `npm run build`; clean.**
- [ ] **Step 5: Commit** (`feat(dashboard): hooks to place given answers and set a mini's expected count`)

---

