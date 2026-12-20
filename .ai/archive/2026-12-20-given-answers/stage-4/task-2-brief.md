### Task 2: The panel's decisions (pure)

**Files:**
- Create: `frontend/src/lib/givenMatching.ts`, `frontend/src/lib/givenMatching.test.ts`, `frontend/src/lib/givenMatchingFixture.ts`

**Interfaces** (all pure; `P` is a `Puzzle` with `given_answers` and `mini_puzzles`):

```ts
export type GivenFilter = "unplaced" | "all" | "feeds_nothing";
export interface GivenRow { id: number; answer: string; length: number; on: { id: number; name: string }[]; feedsNothing: boolean; pending: boolean /* a temporary id */ }
export function givenRows(p: Puzzle, filter: GivenFilter, find: string): GivenRow[];
export function givenTotals(p: Puzzle): { stillNeeded: number; unplaced: number };
export type GivenOp =
  | { kind: "place"; answerId: number; miniId: number; mode: "add" | "only" }
  | { kind: "remove"; answerId: number; miniId: number }
  | { kind: "clear"; answerId: number }
  | { kind: "feedsNothing"; answerId: number; on: boolean };
export type GivenSelection = { kind: "none" } | { kind: "answer"; id: number } | { kind: "fill"; miniId: number };
export type GivenTap = { kind: "answer"; id: number } | { kind: "mini"; id: number } | { kind: "feedsNothing" } | { kind: "unplace" };
export function givenTap(sel: GivenSelection, tap: GivenTap, p: Puzzle): { sel: GivenSelection; ops: GivenOp[] };
export function reconcileGivenSelection(sel: GivenSelection, p: Puzzle): GivenSelection;
export function applyGivenOps(p: Puzzle, ops: GivenOp[]): { given_answers: GivenAnswer[] };   // the optimistic list
export function givenOverfill(p: Puzzle, op: GivenOp): { mini: MiniPuzzle; before: MetaCount } | null;
export function givenOverfillPrompt(mini: MiniPuzzle, before: MetaCount, label: string): { title: string; message: string; confirmLabel: string };
export function checkGivenExpectedInput(text: string): { ok: true; count: number | null; guess: boolean } | { ok: false; message: string };
export function givenHint(sel: GivenSelection, p: Puzzle): string;
```

Rules (each with a test):
- `givenRows`: position order; `length` counts characters without spaces; `on` in mini order; filter `unplaced` = on no mini and not flagged; `find` matches the answer text, case-insensitive.
- `givenTotals`: `stillNeeded` = the sum of positive `need` over the minis (`givenCount`); `unplaced` = answers on no mini and not flagged.
- `givenTap`:
  - none + answer → select it. answer + the same answer → none. answer + another answer → select that one.
  - answer + mini: already on that mini only → none, no ops; on no mini (or flagged) → `place add`; on other minis → `place only` (a move). Then none.
  - answer + feedsNothing → `feedsNothing on` (already flagged → no ops). answer + unplace → `clear` when placed, `feedsNothing off` when flagged, nothing otherwise. Then none.
  - none + mini → fill that mini. fill + the same mini → none. fill + another mini → fill that one.
  - fill + answer: on that mini → `remove`; otherwise → `place add`. The selection stays `fill`.
  - fill + feedsNothing / unplace → none, no ops.
  - A temporary answer (`id < 0`) cannot be selected or operated on.
- `reconcileGivenSelection`: the selected answer or mini no longer exists → none.
- `applyGivenOps`: `place add` appends the mini id (kept in mini order) and clears the flag; `place only` sets it alone and clears the flag; `remove` drops it; `clear` empties `placed_on`; `feedsNothing on` sets the flag and empties `placed_on`; `off` clears the flag.
- `givenOverfill`: only for a `place` op that adds a placement to a mini; uses `isOverfill(givenCount before, givenCount after)`.
- `givenOverfillPrompt`: title `Over the expected count`; message `` `${mini.name} expects ${before.expected} given answers and already has ${before.assigned}. Place ${label} there anyway?` ``; confirm `Place anyway`.
- `checkGivenExpectedInput`: empty → `{ok, count: null, guess: false}`; `/^\d+\??$/` with 1 to 200 → the count and whether it ends `?`; otherwise `Enter a number from 1 to 200, a number followed by ? for a guess, or leave empty.`
- `givenHint`: none → `Tap an answer, then a mini. Or tap a mini to fill it.`; answer → `` `Now tap a mini for ${ANSWER}.` ``; fill → `` `Filling ${mini.name}: tap answers to add or take off.` ``

The fixture: a parent "Soup Test" (id 1) with minis Split Pea (11, expects 2 confirmed), Oxtail (12, expects 1 as a guess), Mock Turtle (13, no count); given answers ARIEL on [11], BAKER on [11, 12], CAROL flagged, DELTA on [], MOCK TURTLE SOUP on [13].

- [ ] **Step 1: Failing tests**: one per rule above, with the fixture's values written out (for example `givenTotals(fx) → { stillNeeded: 0, unplaced: 1 }`; `givenTap({kind:"answer",id:ARIEL},{kind:"mini",id:12},fx).ops → [{kind:"place",answerId:ARIEL,miniId:12,mode:"only"}]`; `givenOverfill(fx,{kind:"place",answerId:DELTA,miniId:11,mode:"add"}) → the Split Pea mini with before.assigned 2`; the same onto Oxtail (a guess) → null).
- [ ] **Step 2: Run, expect failures. Step 3: Implement. Step 4: Run with `src/lib/matching.test.ts`; pass. Prove three rules by mutation (move sent as `add`; over-fill ignoring `confirmed`; `stillNeeded` summing negative needs).**
- [ ] **Step 5: Commit** (`feat(dashboard): the decisions behind sorting given answers onto minis`)

---

