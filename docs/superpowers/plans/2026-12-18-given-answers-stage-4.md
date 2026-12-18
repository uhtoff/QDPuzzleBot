# Given answers, stage 4 (the dashboard panel) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From the dashboard, a solver sorts a puzzle's given answers onto its minis, sees each mini's Assigned / Expect / Need, sets a mini's expected count, and an organiser can rebuild the puzzle's matching tab.

**Architecture:** A panel modelled on the hunt's `MatchingPanel` as built: two tables (the puzzle's given answers, its minis), worked by tap-then-tap in either direction, with a bottom sheet of targets on a phone. Its decisions (rows, what a tap does, over-fill, totals, the expected-count check, the optimistic result) are pure functions in a new `frontend/src/lib/givenMatching.ts`; the component only forwards them. Three optimistic hooks call the routes stage 2 built; one new organiser route rebuilds the tab. The panel opens in a `Modal` from the drawer's "Given answers" section.

**Tech Stack:** React, Mantine, TanStack Query, vitest (node environment, `renderToStaticMarkup`: there is no jsdom); Python / Quart for the one route.

**Spec:** `docs/superpowers/specs/2026-12-17-given-answers-design.md` (build order item 4; section "Dashboard"). Earlier stages' plans are beside this file.

## Global Constraints

- **The hunt's Matching panel, the Arrange board and every existing drawer section behave exactly as before.** Their tests pass unedited.
- Dashboard actions show at once and work in the background; on failure the screen is put back and the user is told (the `givenOptions` pattern in `frontend/src/api.ts`).
- Tap-then-tap is the way to place; no drag, no hover-only control, no modifier keys (no Alt+click). Every clickable row has `rowActivate` keyboard handling and an `aria-pressed` state where it can be selected.
- Works at a phone width: on a narrow screen the two tables are tabs and a tapped answer opens a bottom sheet listing the targets.
- The layout is shown to the user as a before and after from the mocked dashboard and approved **before it is committed**.
- User-facing words: "given answer", "mini", "matching tab"; table headings "Assigned", "Expect", "Need" as the hunt panel has them.
- The rebuild route must **not** hold the puzzle's lock while it awaits `refresh_given_matching_tab` (`bot/core/locks.py`: the refresh may take that lock itself).
- Mini order everywhere is the order of `puzzle.mini_puzzles`.
- An older browser extension reads the same payload: no type field becomes required.
- Tests: Python `PY=~/.local/share/virtualenvs/subpuzzle-stage-3-_PzkyRwr/bin/python`, `timeout 180 $PY -m pytest <files> -q > /tmp/<name>.log 2>&1` as one statement, foreground. Front end from `frontend/` (`node_modules` is a symlink): `npx vitest run <files>`, `npm test`, `npm run build`.
- Gates before the last commit: full pytest, `$PY -m ruff check`, `basedpyright --pythonpath $PY bot/` (0 errors), `npm test`, `npm run build`.
- Work in the worktree `/home/russ/projects/puzzbot/.claude/worktrees/given-answers-1`, branch `given-answers-4`. Do not push.

## Decisions made in this plan (for the user to overrule at the mock-up)

- **Where it opens:** a "Sort onto minis" button in the drawer's "Given answers" section, shown when the puzzle has at least one given answer and one mini. It opens a `Modal` (wide on a desktop, full screen on a narrow one) titled `Matching: <puzzle name>`.
- **What a tap does:** tap an answer then a mini: an unplaced answer goes on it; an answer already on another mini **moves** there. Tap a mini first ("Filling Oxtail") and each answer tapped is **added** to it; tapping one already on it takes it off. A row's ⋯ menu offers "Also on…" (add to a further mini), "Take off <mini>" for each mini it is on, "Edit" and "Remove".
- **Targets beside the minis:** "Feeds nothing", and "Back to unplaced" when the selected answer is placed or flagged.
- **Filter:** chips Unplaced (default) / All / Feeds nothing, and a find box, as the hunt panel has.
- **Head of the panel:** "Still needed N" and "Unplaced N" badges, a link "Open matching tab" (when the puzzle has one), and, for an organiser, a "Rebuild tab" button.
- **No undo toast** (the hunt panel has one; here a move is one tap to reverse).

## Review Focus

1. **A second solver's change arriving mid-action**: the selected answer is removed, or the mini being filled is deleted, by someone else. The selection clears itself and nothing is sent for the missing thing.
2. **Over-fill**: placing past a confirmed count asks first; a guess (`2?`) or no count does not; cancelling changes nothing.
3. **A failed request**: the row goes back where it was and a toast says why; a refusal the server explains (`not_placed`, `bad_mini`) reads as a sentence, not a slug.
4. **Tapping quickly**: two placements of different answers in flight at once both land; the cache is not left showing the first one's state.
5. **A puzzle with given answers and no minis**, and a mini with no expected count: no button to open the panel; a blank Expect and Need.

---

## File Structure

| File | Responsibility |
|---|---|
| `bot/web/actions.py`, `tests/test_web_route_gating.py` | `POST /api/puzzles/<id>/given_matching/rebuild`; `bad_count` carries its `max` on the given route |
| `frontend/src/lib/givenMatching.ts` (new) | Rows, selection, what a tap does, the optimistic result, over-fill, totals, the expected-count check |
| `frontend/src/api.ts` | `usePlaceGiven`, `useGivenFeedsNothing`, `useSetGivenExpected`, `useRebuildGivenMatching`; the cache writer for given answers plus minis; `friendlyError` lines |
| `frontend/src/components/GivenMatchingPanel.tsx` (new) | The panel |
| `frontend/src/components/GivenAnswersSection.tsx`, `PuzzleDrawer.tsx` | The button and the modal |
| `docs/commands.md`, `docs/user-guide.md`, `AGENTS.md`, `docs/PLANS.md` | Guide, parity note, hand-test script |

---

### Task 1: The rebuild route and error text

**Files:**
- Modify: `bot/web/actions.py` (beside the stage 2 given routes; `set_given_expected`'s `bad_count`), `tests/test_web_route_gating.py`
- Test: `tests/test_web_given_matching_rebuild.py` (new), `tests/test_web_given_placements.py` (the `bad_count` body)

**Interfaces:**
- `POST /api/puzzles/<int:puzzle_id>/given_matching/rebuild`, organiser tier (`_route_ctx(_visible_hunt_for_puzzle(puzzle_id), tier="organiser")`), no body.
  - 200 `{"ok": true, "problems": [str, ...]}` (the refresh's problem lines; empty when clean).
  - 400 `{"error": "no_given_answers"}` when the puzzle is a mini, or holds no given answer and has no matching extra.
  - 404 `puzzle_not_found`. A Sheets failure: handled as `rebuild_rollup` handles one (read it and match its status and body).
  - It takes **no** puzzle lock; it loads the puzzle, then awaits `cog.service.refresh_given_matching_tab(hunt_obj, puzzle, rewrite_header_rows=True)`. Audit name `given_matching_rebuild`, written only on a 200.
- `set_given_expected`'s 400 `bad_count` body gains `"max": 200`.
- Registered in `tests/test_web_route_gating.py`'s `EXPECTED` as `"organiser"`.

- [ ] **Step 1: Failing tests**

```python
async def test_rebuild_awaits_the_refresh_with_header_rows_and_returns_its_problems():
    service.refresh_given_matching_tab.assert_awaited_once_with(hunt, puzzle, rewrite_header_rows=True)
    assert (status, body) == (200, {"ok": True, "problems": ["the GivenAnswers 42 table is missing from the matching tab"]})

async def test_rebuild_holds_no_puzzle_lock_while_it_awaits():
    # the fake refresh asserts _PUZZLE_LOCKS[puzzle.id] is not locked when it runs

async def test_rebuild_refuses_a_mini_and_a_puzzle_with_nothing_to_match():   # 400 no_given_answers, refresh not awaited
async def test_rebuild_is_organiser_only():                                    # the route's tier, as the gating census asserts
async def test_rebuild_audits_only_on_success():
async def test_given_expected_bad_count_carries_its_max():                     # {"error": "bad_count", "max": 200}
```

- [ ] **Step 2: Run, expect failures. Step 3: Implement. Step 4: Run with `tests/test_web_route_gating.py`, `tests/test_web_given_placements.py`; then the full suite, ruff, basedpyright.**
- [ ] **Step 5: Commit** (`feat(web): rebuild a puzzle's matching tab from the dashboard`)

---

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

### Task 4: The panel

**Files:**
- Create: `frontend/src/components/GivenMatchingPanel.tsx`, `frontend/src/components/GivenMatchingPanel.test.tsx`
- Modify: `frontend/src/components/GivenAnswersSection.tsx` (the button), `frontend/src/components/PuzzleDrawer.tsx` (the modal, and `childModalOpen` so Escape closes the modal first)

**Interfaces:**
- `<GivenMatchingPanel puzzle={Puzzle} detail={HuntDetail} layout={"desktop" | "phone"} />`: renders from `puzzle` (the live cached copy the drawer already holds) and Task 2's functions; sends through Task 3's hooks.
- Built from the hunt panel's parts where they can be shared without changing them (`rowActivate`, `ConfirmModal`, the `ExpectInput` pattern, `rowBg` colours); the hunt panel itself is not edited except to export a helper if one is needed unchanged.

- [ ] **Step 1: Mock-up for the user, before anything in this task is committed.** Build the panel (Steps 2 to 4), then screenshots from the mocked dashboard (`ops/guide-screenshots`; the stage 1 ad-hoc script at `.superpowers/sdd/2026-12-17-given-answers-stage-1/mockup/shoot-given.mjs` shows how), served on the LAN: the drawer before and after (the new button); the panel with nothing selected; an answer selected; a mini being filled; the row menu; the over-fill question; the expected-count edit; the phone layout with the bottom sheet. Wait for the user's answer and record it in this file under the step.

  *Answer (user, 2026-12-18): "That looks good, really just a modal version of the matching panel which is great". Shown from the built, uncommitted panel rendered against the mocked API (12 screenshots): the "Sort onto minis" button in the drawer, the wide dialog with two tables worked by tap-then-tap, the row menu, the over-fill question, the inline Expect edit, and the phone tabs with the bottom sheet. No drag and no chips.*
- [ ] **Step 2: Failing tests** (`renderToStaticMarkup`, as `MatchingPanel.test.tsx` does): both tables render the fixture's rows in order with the right cells; the default filter hides placed rows; rows carry `role="button"`, `tabindex="0"` and `aria-pressed`; the totals; no "Rebuild tab" without `can_manage`, present with it; no "Open matching tab" link without a matching sheet; the section's button absent with no minis or no given answers. Behaviour beyond markup is covered by Task 2 and Task 3's tests: the component must take every decision from those functions.
- [ ] **Step 3: Implement.** Selection state, `reconcileGivenSelection` on every render of new data, Escape clears the selection, the over-fill `ConfirmModal`, the inline expected edit, the phone tabs and bottom sheet, the ⋯ menu.
- [ ] **Step 4: `npm test`, `npm run build`; clean; skipped count unchanged.**
- [ ] **Step 5: After the user's answer: apply any changes, re-run Step 4, commit** (`feat(dashboard): sort a puzzle's given answers onto its minis`)

---

### Task 5: Docs, hand-test script, gates

**Files:**
- Modify: `docs/user-guide.md`, `docs/commands.md`, `AGENTS.md`, `docs/PLANS.md`

- [ ] **Step 1: `docs/user-guide.md`**: "Given answers" leads with the dashboard way (the panel), the *From Discord:* lines after; remove the "arrives in a later release" sentences. Build-check the guide. If the guide's generated screenshots should gain the panel, add the shot to `ops/guide-screenshots` and say so; otherwise note it as owed.
- [ ] **Step 2: `docs/commands.md`**: beside `!rebuild_matching`, that the dashboard's "Rebuild tab" does the same for a puzzle.
- [ ] **Step 3: `AGENTS.md`**: the panel's decisions live in `frontend/src/lib/givenMatching.ts`; the rebuild route awaits the refresh with no puzzle lock.
- [ ] **Step 4: `docs/PLANS.md`**: "Given answers, stage 4: to check on test", written from the code and marked as not run: the button's presence rules; each tap rule; the row menu; over-fill; the expected edit; a failed request (stop the bot mid-action); two tabs open (one follows the other); a second person deleting the selected answer; a phone; an organiser's "Rebuild tab" and a non-organiser not seeing it; the sheet and Discord agreeing with the panel after each; ten quick placements and what the server load page shows (each placement is one board push, and every open tab refetches the board).
- [ ] **Step 5: Final gates**; report each result line and the skipped counts.
- [ ] **Step 6: Commit** (`docs(answers): given answers stage 4: the dashboard panel, hand-test script`)
- [ ] **Step 7: Stop.** Report what was built, the gate results and the commit ids.
