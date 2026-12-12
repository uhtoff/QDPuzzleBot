# Sortable Puzzle Lists Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let solvers sort the All puzzles table and each By group list by Puzzle, Solution, Len, Status, Priority or Type, on top of the existing filters, with a Reset sort button.

**Architecture:** A pure `lib/puzzleSort.ts` owns the sort value, the click cycle and the comparator; `sortPuzzles` moves there (re-exported from `util.ts`) and gains an optional sort. `lib/sortStorage.ts` remembers each view's sort per hunt, like `filterStorage.ts`. HuntBoard holds one sort per view and hands it to `PuzzleTable` (clickable headings) and `BoardGroup` (via a "Sort by" picker in the filter bar).

**Tech Stack:** React 18 + Mantine, TypeScript, Vitest (+ Testing Library for components).

**Spec:** `docs/superpowers/specs/2026-12-12-puzzle-list-sort-design.md`

## Global Constraints

- Branch is based on local `staging` (not `main`); merge target is `staging`.
- This worktree has no `frontend/node_modules`: before Task 1 run `cd frontend && npm ci` (or symlink the main checkout's `../../../frontend/node_modules`).
- Commands run from `frontend/`: tests `timeout 120 npx vitest run <files> > /tmp/vitest.log 2>&1`; types `timeout 180 npx tsc --noEmit > /tmp/tsc.log 2>&1`.
- Sorting never changes which rows show: it orders only the rows the filter leaves.
- A chosen column does NOT force solved puzzles to the bottom; ties fall back to the default order (unsolved first, priority, meta kind, id).
- By group: the group's target puzzle stays pinned at the top whatever the sort.
- Blank values (no solution, no status, no priority, no type) sort last in BOTH directions.
- Arrange (`DragBoard.tsx`) keeps calling `sortPuzzles(puzzles, groupCode)` unchanged.
- User-visible copy: button "Reset sort"; picker label "Sort by"; column labels exactly as the headings: Puzzle, Solution, Len, Status, Priority, Type.
- Show the user a before/after mock-up (mocked dashboard, served on `0.0.0.0`, LAN URL) before committing Task 3's UI.

## Review Focus

- Descending sort with blanks: blanks must still be last, not first — pinned in Task 1.
- Mixed-case statuses ("In Progress" vs "in progress") must sort together — pinned in Task 1.
- Sort persisted for a hunt, then a stored value with an unknown column/dir (old or damaged storage) must load as no sort — pinned in Task 2.
- Switching hunts must not write one hunt's sort under the other's key — handled by saving in the setter (Task 3), same as the filter.
- Accented names ("Éclair" vs "Eclair") must sort next to each other — pinned in Task 1.

---

### Task 1: Sort logic

**Files:**
- Create: `frontend/src/lib/puzzleSort.ts`
- Modify: `frontend/src/util.ts:150-178` (move `META_KIND_RANK`, `metaKindRank`, `sortPuzzles` out; re-export `sortPuzzles`)
- Test: `frontend/src/lib/puzzleSort.test.ts`

**Interfaces:**
- Produces:
  - `export type SortColumn = "name" | "solution" | "len" | "status" | "priority" | "type";`
  - `export type SortDir = "asc" | "desc";`
  - `export type PuzzleSort = { column: SortColumn; dir: SortDir } | null;` (`null` = default order)
  - `export const SORT_COLUMNS: { value: SortColumn; label: string }[]` — in heading order with the labels above.
  - `export function nextSort(current: PuzzleSort, column: SortColumn): PuzzleSort` — other/no column → `{column, "asc"}`; same column asc → desc; same column desc → `null`.
  - `export function sortPuzzles(puzzles: Puzzle[], groupCode?: string | null, sort?: PuzzleSort): Puzzle[]` — signature-compatible with today's.

- [ ] **Step 1: Write the failing tests** in `puzzleSort.test.ts`, using a small `mk(partial)` Puzzle factory (id, name, solution, status, priority, puzzle_type, solved, meta_kind, rounds). Each case uses ≥3 puzzles, chosen so the default order disagrees with the expected order:
  - `nextSort` cycles: `nextSort(null,"name")` → asc; → desc; → `null`; `nextSort({column:"name",dir:"desc"},"len")` → `{len, asc}`.
  - without a sort, output equals today's order (copy the current rules: solved last, priority, meta kind, id).
  - `name` asc: `["banana","Apple","cherry"]` → Apple, banana, cherry; desc reverses; `"Éclair"` sorts adjacent to `"Eclair"` (fold with `foldForSearch` from `./searchText`, or `localeCompare(…, {sensitivity:"base"})`).
  - `solution` asc and desc: puzzles with `solution: null` come last in both.
  - `len`: solutions `"AB CD"` (4), `"X"` (1), `"ABC"` (3) → 1,3,4 asc; uses `answerLength`-equivalent letter/digit count; null solution last both ways.
  - `status` asc: `["stuck","In Progress","unstarted","solved",null,"weird"]` → unstarted, In Progress, stuck, solved, weird, null; desc → weird, solved, stuck, In Progress, unstarted, null. Rule: unknown values rank after the known list; desc reverses every non-blank value; blank stays last.
  - `priority` asc: very high, high, medium, low, unset-last (use `priorityRank` from `./priority`); desc: low, medium, high, very high, unset.
  - `type` A–Z on `puzzle_type`, null last both ways.
  - a solved puzzle is NOT sunk when a column is chosen: name asc with `Apple` solved still puts Apple first.
  - ties fall back to default: two puzzles with equal `name`, one priority high → high first.
  - target pin: with `groupCode "G"` and the target named `"zzz"`, name asc still has the target first.

- [ ] **Step 2: Run tests, confirm they fail** — `timeout 120 npx vitest run src/lib/puzzleSort.test.ts > /tmp/vitest.log 2>&1`; expect module-not-found failures.

- [ ] **Step 3: Implement `puzzleSort.ts`.** Move `META_KIND_RANK`/`metaKindRank`/the default comparator from `util.ts` unchanged. Status rank table (lowercased keys): `unstarted 0, unsolved 1, "in progress" 2, "partially solved" 3, stuck 4, "needs extraction" 5, "needs submission" 6, solved 7, backsolved 8`; unknown values rank 9 then compare A–Z; blank is handled by the blanks-last rule. Comparator order: target pin → blank check (blank last regardless of dir) → column compare × dir → default order. In `util.ts` replace the moved code with `export { sortPuzzles } from "./lib/puzzleSort";` and drop the now-unused `priorityRank` import if nothing else uses it.

- [ ] **Step 4: Run tests and types** — vitest file above → PASS; `npx tsc --noEmit` → no errors.

- [ ] **Step 5: Mutation check** — swap the blanks-last rule to apply `dir` and confirm the solution/desc test goes red; restore by editing back.

- [ ] **Step 6: Commit** — `git add frontend/src/lib/puzzleSort.ts frontend/src/lib/puzzleSort.test.ts frontend/src/util.ts && git commit -m "feat(dashboard): puzzle list sort logic"`

### Task 2: Remembered sort

**Files:**
- Create: `frontend/src/lib/sortStorage.ts`
- Test: `frontend/src/lib/sortStorage.test.ts`

**Interfaces:**
- Consumes: `PuzzleSort`, `SORT_COLUMNS` from Task 1.
- Produces: `export type SortView = "board" | "all";` `parseStoredSort(raw: string | null): PuzzleSort`, `serialiseSort(s: PuzzleSort): string`, `loadSort(uid: string | undefined, view: SortView): PuzzleSort`, `saveSort(uid: string | undefined, view: SortView, s: PuzzleSort): void`. Key `puzzbot.boardSort.${uid}.${view}`. Mirror `filterStorage.ts` (every storage access in try/catch).

- [ ] **Step 1: Failing tests** (mirror `filterStorage.test.ts`): round-trips `{column:"status",dir:"desc"}` and `null`; `parseStoredSort` returns `null` for `null`, `"{not json"`, `"42"`, `'{"column":"colour","dir":"asc"}'`, `'{"column":"name","dir":"up"}'`.
- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run tests → PASS; tsc clean.**
- [ ] **Step 5: Commit** — `feat(dashboard): remember each view's puzzle sort per hunt`

### Task 3: Sort UI in both views

**Files:**
- Create: `frontend/src/components/SortableTh.tsx`, `frontend/src/components/PuzzleSortControls.tsx`
- Modify: `frontend/src/components/PuzzleTable.tsx` (Props, headings, `filtered` memo), `frontend/src/components/BoardGroup.tsx` (Props + `sortedRows` memo at ~line 322), `frontend/src/pages/HuntBoard.tsx` (state, load-on-uid effect ~line 255, setters, props to both views)
- Test: `frontend/src/components/PuzzleTable.sort.test.tsx` (follow the render/provider setup in an existing component test such as `MiniPuzzlePanel.test.tsx`)

**Interfaces:**
- Consumes: Task 1 `PuzzleSort`, `SortColumn`, `SORT_COLUMNS`, `nextSort`, `sortPuzzles(…, sort)`; Task 2 `loadSort`/`saveSort`.
- Produces:
  - `SortableTh({ column, label, sort, onSort, ...thProps })` — a `Table.Th` whose content is an `UnstyledButton` (label + `IconArrowUp`/`IconArrowDown` when active, `IconSelector` dimmed otherwise); sets `aria-sort` ("ascending"/"descending"/"none"); click calls `onSort(nextSort(sort, column))`.
  - `PuzzleSortControls({ sort, onChange, picker })` — when `picker`, a Mantine `Select` labelled "Sort by" (data `SORT_COLUMNS`, clearable; picking sets `{column, "asc"}`, clearing sets `null`) plus a direction `ActionIcon` (disabled when `sort` null) toggling asc/desc; always a "Reset sort" subtle xs button styled like "Reset filters" (`IconArrowsSort` or `IconSortAscending` off-variant), `disabled={sort === null}`, click → `onChange(null)`.
  - `PuzzleTable` new props `sort: PuzzleSort; onSortChange: (s: PuzzleSort) => void`. `BoardGroup` new prop `sort: PuzzleSort`.

- [ ] **Step 1: Failing component test** `PuzzleTable.sort.test.tsx`: render `PuzzleTable` with three puzzles (names `banana`, `Apple`, `cherry`; give `banana` priority "very high" so default order puts it first) and a filter hiding `cherry` (`statuses` excluding its status). Assert row order by puzzle-name cells: default → banana, Apple; click "Puzzle" heading → `onSortChange` called with `{column:"name",dir:"asc"}`; rerender with that sort → Apple, banana, and cherry still absent; heading has `aria-sort="ascending"`.
- [ ] **Step 2: Run, confirm fail.**
- [ ] **Step 3: Implement `SortableTh`, `PuzzleSortControls`, and wire `PuzzleTable`**: `filtered = sortPuzzles(puzzles.filter(...), null, sort)`; the six headings become `SortableTh`; Links/Group/Activity/Actions stay plain; pass `<PuzzleSortControls sort={sort} onChange={onSortChange} picker={false} />` as a child of `PuzzleFilterBar` after the Debug tags checkbox.
- [ ] **Step 4: Wire By group**: `BoardGroup`'s memo becomes `sortPuzzles(rows ?? group.puzzles, group.group_code, sort)` (add `sort` to deps); the By group view in `HuntBoard.tsx` passes `sort` to each `BoardGroup` and renders `<PuzzleSortControls picker sort={boardSort} onChange={changeBoardSort} />` as a child of its `PuzzleFilterBar`.
- [ ] **Step 5: HuntBoard state**: `const [boardSort, setBoardSort] = useState(() => loadSort(uid, "board"))` and `allSort` likewise; reload both in the existing `[uid]` effect; setters save in the setter (not an effect), following `updateFilter`'s comment.
- [ ] **Step 6: Run** the new test + Task 1/2 tests + `src/lib/puzzleFilter.test.ts` → PASS; `npx tsc --noEmit` → clean.
- [ ] **Step 7: Mock-up for the user** — serve the mocked dashboard on `0.0.0.0` (see `ops/guide-screenshots` for the mock setup), give the LAN URL for By group and All puzzles before/after. **Wait for the user's OK** before committing.
- [ ] **Step 8: Commit** — `feat(dashboard): sort the puzzle lists by column, with Reset sort`

### Task 4: User guide

**Files:**
- Modify: `docs/user-guide.md` (after the "Reset filters" paragraph, ~line 226)

- [ ] **Step 1:** Add a short paragraph: in All puzzles click a heading to sort (again to reverse, a third time for the usual order); in By group use **Sort by** — each group's target puzzle stays on top; sorting works on whatever the filters leave; solved puzzles are sorted like any other (use Hide solved to drop them); **Reset sort** returns to the usual order; remembered per hunt and view in your browser. No screenshot regeneration in this plan (offer it to the user).
- [ ] **Step 2: Build-check** per the guide upkeep convention (`cd frontend && timeout 300 npm run build > /tmp/build.log 2>&1` → exit 0).
- [ ] **Step 3: Commit** — `docs(guide): sorting the puzzle lists`

## Verification

- `timeout 300 npx vitest run > /tmp/vitest-all.log 2>&1` from `frontend/` → all pass; skipped count unchanged from before.
- `timeout 180 npx tsc --noEmit` clean.
- Hand-test on the test site after merge to staging: (1) All puzzles, filter Status=stuck, click Puzzle → stuck puzzles A–Z only; click again → Z–A; again → usual order. (2) By group, Sort by Solution → within each group, target first, then answers A–Z, unanswered last. (3) Reload → both sorts kept; Reset sort → usual order, button greys out.
