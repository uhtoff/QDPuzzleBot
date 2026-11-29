# Multiple answers stage 4b — the Matching panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Matching panel — answers on the left, metas on the right, two taps to place — that
feels instant (pending-operation queue), docked as a slide-out in Arrange for organisers and as a
"Matching" view for every other solver; phone layout "Matching | Board".

**Architecture:** All rules are pure TypeScript in `frontend/src/lib/matching.ts` (counting rule
mirroring `bot/core/matching.py`, `applyPending`, row builder, tap flow, inverse ops) and
`frontend/src/lib/pendingQueue.ts` (send-one-at-a-time queue), each with vitest. One
`MatchingPanel` component renders them; it is mounted by `DragBoard` (Arrange) and by
`HuntBoard` (Matching view). No new placement API — existing routes, called through plain
request functions extracted in `api.ts`.

**Tech Stack:** React 18, Mantine, @tanstack/react-query, @dnd-kit (board only), vitest.

**Spec:** `docs/superpowers/specs/2026-11-29-multiple-answers-stage-4-design.md` — "The counting
rule", "Worked examples", "Stage 4b", "Reconciled with staging fa89d16e". The prototype
`docs/superpowers/specs/2026-11-29-matching-panel-prototype.html` is authoritative for layout,
wording and flow (open it; it is throwaway code — do not copy its CSS).

## Global Constraints

- Frontend checks, from `frontend/`: `npx vitest run <files>` while iterating;
  before each commit `npx vitest run` (whole suite; compare the skipped count — it must not move),
  `npx tsc --noEmit`, `npm run lint` if the script exists. Wrap each in `timeout 300`.
- Mantine conventions of the existing dashboard; no new dependencies.
- The board payload's `answers[].placements` are already **effective** (server-filtered), and
  minis are not in the payload: the TS rule needs no edge check for placements and no
  `parent_puzzle_id` test. Feeder = `!puzzle.is_meta`. A `feeds` tag to G =
  `puzzle.rounds.some(r => r.id === G && r.edges.includes("feeds"))`.
- Listed metas: board groups with `group_type === "Metapuzzle"`, `target_puzzle_id > 0`, not
  metameta (≥1 feeds member and every feeds member `is_meta`). A meta is named by its group name.
- The panel's puzzle set = union of all board groups' puzzles, de-duplicated by id.
- User copy says "tag", never "edge". Placements are instant on screen; the server work is behind.
- Do not push.

## Review Focus

1. A refetch (board push or the 30 s poll) landing between two queued taps must not undo the
   second (Task 3 test; the spec's pinned case).
2. A tapped row that another user's change removes from the list → selection clears, no crash
   (Task 4 `reconcileSelection` test).
3. Fill mode on a meta, then the meta is deleted by someone else → fill mode ends (same test).
4. Over-fill check computed on data **including** pending ops: two quick taps that together
   over-fill a confirmed meta — the second asks (Task 2 test).
5. A puzzle with 2 answers where one is placed and one excluded: both rows appear under "All",
   neither under "Unassigned" (Task 2 rows test).

---

### Task 1: Request functions and the expected-count hook

**Files:** `frontend/src/api.ts`; test `frontend/src/api.matching.test.ts` only if `api.ts`
already has unit tests nearby (else none — note it in the report).

**Produces:**

```ts
export function placeAnswerRequest(p: { puzzleId: number; answerId: number; groupCode?: string; mode: PlaceMode | "clear" }): Promise<{ ok: boolean; sheet_warning?: string }>
export function retagRequest(p: { puzzleId: number; metaCode: string; mode: RetagMode; edge?: EdgeType }): Promise<{ ok: boolean; sheet_warning?: string }>
export function feedsNothingRequest(p: { puzzleId: number; on: boolean; answerId: number | null }): Promise<{ ok: boolean; sheet_warning?: string }>
export function setExpectedFeedingAnswersRequest(p: { tagGroupId: number; count: number | null; guess: boolean }): Promise<{ ok: boolean }>
export function useSetExpectedFeedingAnswers(uid: string)   // mutation; invalidates ["hunt", uid]
```

The three existing hooks (`usePlaceAnswer`, `useRetagPuzzle`, `useFeedsNothing`) call the new
functions — same paths and bodies as today (route for the count:
`POST /api/tag_groups/<id>/expected_feeding_answers`, body `{count, guess}`).

- [ ] Steps: extract; `tsc`; vitest suite green; commit
  `refactor(dashboard): placement request functions; expected feeding answers hook`.

### Task 2: `lib/matching.ts` — rule, pending ops, rows

**Files:** create `frontend/src/lib/matching.ts`, `frontend/src/lib/matching.test.ts`.

**Produces (exact names):**

```ts
export interface MetaCount { groupId: number; assigned: number; pending: number; expected: number | null; confirmed: boolean; need: number | null }
export function listedMetas(board: BoardGroup[], puzzles: Puzzle[]): BoardGroup[]   // board order
export function groupCount(g: BoardGroup, puzzles: Puzzle[]): MetaCount
export function huntTotals(board: BoardGroup[], puzzles: Puzzle[]): { stillNeeded: number; unassigned: number }
export function isOverfill(before: MetaCount, after: MetaCount): boolean
export function formatExpected(c: MetaCount): string    // "5" | "6?" | "–"
export function formatNeed(c: MetaCount): string        // "2" | "2?" | "" | "1 over"
export function panelPuzzles(board: BoardGroup[]): Puzzle[]

export type PendingOp =
  | { kind: "place"; puzzleId: number; answerId: number; groupId: number; groupCode: string; mode: "add" | "only" }
  | { kind: "clearAnswer"; puzzleId: number; answerId: number }
  | { kind: "feedsNothing"; puzzleId: number; answerId: number | null; on: boolean }
  | { kind: "retag"; puzzleId: number; groupId: number; groupCode: string; mode: "add" | "move" | "remove" }
export function applyPending(puzzles: Puzzle[], board: BoardGroup[], ops: PendingOp[]): Puzzle[]  // pure, no mutation of inputs

export type RowFilter = { kind: "unassigned" } | { kind: "all" } | { kind: "feedsNothing" } | { kind: "meta"; groupId: number }
export interface MatchRow { key: string; puzzleId: number; answerId: number | null; puzzleName: string; answer: string | null; length: number | null; state: "assigned" | "excluded" | "unassigned"; metaIds: number[]; solved: boolean }
export function buildRows(puzzles: Puzzle[], opts: { filter: RowFilter; find: string; sort: { col: "puzzle" | "answer" | "len"; dir: "asc" | "desc" } }): { answers: MatchRow[]; unsolved: MatchRow[] }
export function opFor(row: MatchRow, target: { kind: "meta"; groupId: number; groupCode: string } | { kind: "feedsNothing" } | { kind: "unassign" }, puzzles: Puzzle[]): PendingOp[]
export function inverseOps(row: MatchRow, puzzles: Puzzle[], board: BoardGroup[]): PendingOp[] | null  // null = no Undo offered
```

Rules (from the spec, verbatim — do not re-derive):
- Counting: spec "The counting rule". Row keys `a:<pid>:<aid>` / `p:<pid>`. Rows: one per answer
  of a feeder; one per feeder with no answers; completed puzzles (`expected_answers === 0`) not
  listed. Unsolved section = rows with `answerId === null` and the puzzle unsolved; everything
  else in answers. Find = case-insensitive substring on puzzle name or answer. Len = letters
  excluding spaces. "Unassigned" filter = state unassigned (a no-answer row: untagged to any
  meta target and not flagged); "All" = every row; "Feeds nothing" = excluded; "meta" = rows
  placed on / pending for that meta.
- `applyPending` effects: place add → push gid to the answer's placements, clear `no_meta` on
  answer and puzzle, add a `feeds` round if absent; place only → placements `[gid]`, same flags,
  feeds round added; clearAnswer → placements `[]`, answer `no_meta=false`; feedsNothing answer →
  that answer `no_meta=on`, `placements=[]` when on; whole puzzle → puzzle `no_meta=on`;
  retag add → add feeds round; move → rounds with a group_code become just this one (feeds);
  remove → drop that round. It does **not** model the server's complete-puzzle tag drop.
- `opFor` = the spec's "What a tap does" table, row for row (unassigned answer → place add;
  placed answer → place only; Back to unassigned on an excluded answer → `clearAnswer` +
  `feedsNothing off`; unsolved puzzle: untagged → retag add, matched → retag move, Back to
  unassigned → retag remove for each matched meta / feedsNothing off).
- `inverseOps`: previous state unassigned → the op that returns it there; placed on exactly one
  meta → place only / retag move back to it; anything else → `null`.

- [ ] **Step 1: Failing tests:**
  - The spec's fixture as `Puzzle`/`BoardGroup` objects (P14's PEACH has `placements: []` —
    the payload is effective; P15 is absent — minis are not in the payload; M1 `is_meta: true`).
    `groupCount` for FIRE/WATER/SKY/EARTH = the spec's table; `huntTotals` = `{6, 4}`;
    `listedMetas` excludes SUN.
  - All 8 over-fill rows, "after" built with `applyPending` (P2's first answer: append the answer
    with `placements: [FIRE]`, `solved: true`, in the fixture copy).
  - `test overfill counts pending ops`: PLUM→FIRE pending, then LIME→FIRE → asks.
  - `formatExpected` / `formatNeed` all cases.
  - `buildRows`: Unassigned filter on the fixture gives keys {LIME, P6, PLUM, PEACH} with P6 in
    `unsolved`; find "li" gives LIME only (case-insensitive); sort by len desc orders
    LEMON(5) before KIWI(4); a puzzle with one placed + one excluded answer shows 2 rows under All,
    0 under Unassigned.
  - `opFor`: one assertion per row of the spec's table (8).
  - `inverseOps`: unassigned answer placed → `[clearAnswer]`; answer moved from FIRE → `[place only FIRE]`;
    answer on two metas → `null`.
  - `applyPending` does not mutate its inputs (deep-equal check of the input after the call).
- [ ] **Step 2: FAIL → Step 3: implement → Step 4: PASS → Step 5: commit**
  `feat(dashboard): matching rules in TypeScript — counts, pending ops, rows`

### Task 3: `lib/pendingQueue.ts`

**Files:** create `frontend/src/lib/pendingQueue.ts`, `frontend/src/lib/pendingQueue.test.ts`.

**Produces:**

```ts
export interface QueueDeps { send(op: PendingOp): Promise<{ sheet_warning?: string }>; refetch(): Promise<void>; onChange(ops: PendingOp[]): void; onError(op: PendingOp, message: string): void; onWarning(message: string): void }
export class PendingQueue { constructor(deps: QueueDeps); enqueue(op: PendingOp): void; get ops(): PendingOp[] }
```

Algorithm (pinned): ops are sent one at a time in order. When an op's request resolves, start
`refetch()` (react-query `refetchQueries`, which cancels and restarts an in-flight fetch, so the
data it delivers started after the request finished); the op leaves `ops` only when **that**
refetch resolves. On request failure: drop the op immediately, call `onError` with the server's
message (`ApiError` text), continue with the next. `onChange` after every change to `ops`.

- [ ] **Step 1: Failing tests** with deferred promises: two ops queued → second not sent before
  the first resolves; a refetch resolving between them leaves the second in `ops`; the first
  leaves only after its own refetch resolves; a failing first op is dropped, `onError` called
  once, second still sent; `sheet_warning` → `onWarning`.
- [ ] **Steps 2–5:** FAIL → implement → PASS → commit `feat(dashboard): pending operations queue`.

### Task 4: `MatchingPanel` (desktop layout)

**Files:** create `frontend/src/components/MatchingPanel.tsx`; add pure helpers
`tapResult` / `reconcileSelection` to `lib/matching.ts` with tests.

**Produces:**

```ts
export type Selection = { kind: "none" } | { kind: "row"; key: string } | { kind: "fill"; groupId: number }
export function tapResult(sel: Selection, tap: { kind: "row"; row: MatchRow } | { kind: "target"; target: OpTarget } | { kind: "meta"; groupId: number; groupCode: string } | { kind: "escape" }, puzzles: Puzzle[]): { sel: Selection; ops: PendingOp[] }
export function reconcileSelection(sel: Selection, rowKeys: Set<string>, metaIds: Set<number>): Selection
export function MatchingPanel(props: { detail: HuntDetail; uid: string; layout: "desktop" | "phone"; onPick?: (puzzleId: number) => void }): JSX.Element
```

(`OpTarget` = the target union in `opFor`.) Behaviour = spec "Header", "Answers list", "Metas
list", "Tap flow", "Instant", "Over-fill prompt", toast + Undo, row menu "Also feeds…" (opens
`AddToGroupPicker` in add mode — for an answer row it lists listed metas and queues `place add`),
`Expect` inline edit (`6`, `6?`, empty = unknown → `useSetExpectedFeedingAnswers`), clicking the
Assigned **number** (only with nothing selected) sets the meta filter chip, pending mark on rows
with a queued op. Undo toast text `"KIWI → Fire · Undo"`; when the moved answer's puzzle is
solved, append `" (the channel stays where it is)"`. Over-fill confirm uses `ConfirmModal`:
title "Over the expected count", message
`"{meta} expects {expected} answers and already has {assigned+pending}. Place {answer or puzzle} there anyway?"`,
confirm label "Place anyway". The panel owns its own `ConfirmModal` and picker instances
(not DragBoard's).

- [ ] **Step 1: Failing tests** (`tapResult`): answer-first flow places and clears selection;
  tapping the selected row again cancels; escape cancels; meta-first enters fill and each row tap
  yields ops while staying in fill; tapping the fill meta again ends it.
  `reconcileSelection`: missing row key → none; missing fill meta → none. One static-markup test
  of `MatchingPanel` (`renderToStaticMarkup` inside `MantineProvider` + a `QueryClientProvider`)
  on the fixture: header shows "Still needed 6" and "Unassigned 4"; metas list shows "3 +1",
  "6?", "1 over".
- [ ] **Steps 2–5:** FAIL → implement → PASS → commit `feat(dashboard): Matching panel`.

### Task 5: Mounting — Arrange slide-out, Matching view, phone

**Files:** `frontend/src/components/DragBoard.tsx`, `frontend/src/pages/HuntBoard.tsx`,
`frontend/src/lib/boardViews.ts` (+ test), `frontend/src/components/MatchingPanel.tsx`.

- `boardViews` gains `{ label: "Matching", value: "matching", width: 110 }` when
  `!opts.canManage && !opts.archived` (new option `archived: boolean`); test cases: solver on a
  live hunt sees it, organiser does not, archived hides it.
- `DragBoard` receives `isNarrow` from `HuntBoard`. Desktop: a `Matching` button reading
  `"Matching ▸ {unassigned} unassigned · {stillNeeded} needed"`; open state remembered in
  `localStorage` key `puzzbot.matchingOpen` (default closed); open → panel slides in from the left
  (~640px, Mantine `Transition`), and board groups with `bucket` `"unassigned"` /
  `"feeds_nothing"` are not rendered. Narrow: a `SegmentedControl` "Matching | Board", Matching
  first; inside the panel (`layout="phone"`) tabs "Answers · N" / "Metas · need N", tapping an
  answer opens a bottom `Drawer` "Place {answer} · {puzzle}" with the metas list; tapping a meta
  in the Metas tab starts fill mode and switches to Answers.
- `HuntBoard` renders `<MatchingPanel layout={isNarrow ? "phone" : "desktop"} />` full width for
  `shown === "matching"`.
- [ ] Steps: boardViews test first (FAIL→PASS); implement; vitest suite (skipped count unchanged),
  tsc; commit `feat(dashboard): Matching panel in Arrange and a Matching view for solvers`.

### Task 6: Board drops ask on over-fill; docs

**Files:** `frontend/src/components/DragBoard.tsx`, `docs/user-guide.md`.

- Before `runPlace(pid, aid, "only", code)` (chip drop) and `requestMove`/`runRetag(... "move")`
  (card drop) onto a listed meta: compute `isOverfill(groupCount(before), groupCount(after))`
  with `applyPending` of the equivalent op; if true, show the same over-fill `ConfirmModal`
  copy as the panel; proceed on "Place anyway".
- `docs/user-guide.md`: a "Matching panel" section (where it is, the two-tap flow, fill mode,
  expected counts and `!feeders`, over-fill prompt, Undo and the channel note).
- [ ] Steps: implement; vitest + tsc; commit `feat(dashboard): over-fill prompt on board drops; Matching panel guide`.

### Task 7: Hand-over checks (controller)

Build (`npm run build`), serve per the project's run instructions on `0.0.0.0` if a local stack is
available; otherwise list for the user what to check on test after push: desktop slide-out,
phone "Matching | Board" on a real phone, fill mode, Undo, over-fill prompt, a solver (non-organiser)
seeing the Matching view. Report each as user-checked / unchecked.
