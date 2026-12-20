### Task 6: Dashboard drawer section

**Files:**
- Create: `frontend/src/lib/given.ts`, `frontend/src/lib/given.test.ts`, `frontend/src/components/GivenAnswersSection.tsx`, `frontend/src/components/GivenAnswersSection.test.tsx`
- Modify: `frontend/src/types.ts` (`Puzzle.given_answers?: GivenAnswer[]`, `GivenAnswer = {id, answer, position, feeds_nothing}`), `frontend/src/api.ts` (`useAddGiven`, `useEditGiven`, `useRemoveGiven`; `friendlyError` lines for `given_duplicates`, `given_duplicate`, `given_on_mini`, `too_many_given`, `given_not_found`, `bad_given`), `frontend/src/components/PuzzleDrawer.tsx`

**Interfaces:**
- Consumes: Task 5's routes, Task 1's payload field.
- Produces: `parseGiven(text): string[]`, `givenKey(text): string`, `duplicates(existing, fresh): string[]`, `withoutDuplicates(existing, fresh): string[]`; `<GivenAnswersSection puzzle={...} huntUid={...} />`.

- [ ] **Step 1: Mock-up for the user, before any component code is committed**

A before and after of the puzzle drawer from the mocked dashboard, served on the LAN (`0.0.0.0`, report the `hostname -I` address): the drawer of a puzzle with none (a single "Add given answers" control), with 45 (a count, the list as chips, edit and remove on each), the paste box open, and the three-way duplicates question. Wait for the user's answer and record it in this file under the step. No Alt+click anywhere; touch works by tap.

- [ ] **Step 2: Write the failing `given.test.ts`**: the same cases, values and expected results as `tests/test_given_rules.py` for parse, key, `duplicates` and `withoutDuplicates` (throwing `RangeError` where Python raises `TooManyGiven`; length is left to the server).

- [ ] **Step 3: Run, expect failures.** Run: `npx vitest run src/lib/given.test.ts` in `frontend/`.

- [ ] **Step 4: Implement `given.ts`; run; expect pass.**

- [ ] **Step 5: Write the failing component tests**

```tsx
it("is not shown for a mini")
it("adds a clean paste at once: chips appear before the request resolves")
it("asks when the paste repeats the list, and 'Add without duplicates' sends duplicates: 'skip'")
it("puts the chips back and shows a toast when the request fails")
it("removes a chip at once and restores it on failure")
it("asks before an edit that matches another given answer, and sends confirm_duplicate on Change")
```

- [ ] **Step 6: Implement the section and the hooks, as approved in Step 1**

Optimistic for add, edit and remove (the pattern the drawer's other answer actions use, with the failure toast). The duplicates question is asked on the client from `duplicates(...)` before anything is sent; a 409 from the server (the list changed meanwhile) reopens the same question with the server's list. Mounted in `PuzzleDrawer.tsx` for any puzzle that is not a mini.

- [ ] **Step 7: Run `npm test` and `npm run build` in `frontend/`; expect both clean.**

- [ ] **Step 8: Commit** (`feat(dashboard): given answers in the puzzle drawer`)

---

