# Task 4 report: the panel (uncommitted, awaiting the mock-up answer)

Status: DONE_WITH_CONCERNS (the concerns are small; see the end). Nothing committed or pushed.

## What was built

- `frontend/src/components/GivenMatchingPanel.tsx` (new)
  - `GivenMatchingPanel` :42, props `puzzle`, `detail`, `layout`, plus `initialFilter` (tests only, see below) and `onBusyChange`.
  - reconcile on new puzzle data :83; Escape clears the selection (window listener, as the hunt panel) just below.
  - `busy` :95, reported through `onBusyChange` (and `false` on unmount).
  - `dispatch` :106 (each op through its hook, `shown` cumulative: `applyGivenOps(puzzle, ops.slice(0, i + 1))`; nothing sent for a negative id).
  - `commit` :116 (over-fill check on each op against the state after the ops before it; any hit opens `ConfirmModal` with `givenOverfillPrompt`; confirm dispatches, dismiss sends nothing).
  - `tap` :130 (every tap through `givenTap`; the selection is set from its result at once, so a cancelled over-fill also leaves the selection where a cancelled tap would: cleared after an answer→mini tap, still filling in fill mode).
  - `saveExpected` :142, `doRebuild` :154, the edit flow (planEdit + duplicate question) after it.
  - the answers table (Answer | Len | On | ⋯), the minis table (# | Mini | Assigned | Expect | Need, plus "Feeds nothing" and "Back to unplaced" rows), head, Filling bar, phone tabs, bottom `Drawer` :403, the over-fill `ConfirmModal`, the "Also on…" modal, the edit modal; `ExpectInput` :495 (the hunt panel's few lines, copied).
- `frontend/src/components/GivenAnswersSection.tsx`: new optional prop `onSortOntoMinis`; beside "Add more" a light "Sort onto minis" button (:173) when there are given answers, at least one mini and the callback; with given answers and no minis, the dimmed hint "Add minis to sort these onto." (:177). Nothing else changed (the doc comment's "placing them on minis comes later" updated).
- `frontend/src/components/PuzzleDrawer.tsx`: `matchingFor` (:96, the puzzle id the panel is open for), `matchingBusy` (:98), `matchingOpen` (:100), an effect clearing `matchingFor` when `puzzle?.id` changes; the drawer's `closeOnEscape={!childModalOpen && !matchingOpen}`; the `Modal` (:462) `size="72rem"`, `fullScreen` under `useMediaQuery("(max-width: 768px)")`, title `Matching: <name>`, `closeOnEscape={!matchingBusy}`, body padding 0; the panel mounted only while open, from the drawer's live `puzzle`.
- Tests: `frontend/src/components/GivenMatchingPanel.test.tsx` (10, new); `GivenAnswersSection.test.tsx` +3 (its `render` helper gained an optional `onSortOntoMinis` argument; existing tests untouched in content).

## Choices the brief left open, and why

1. **Modal state lives in the drawer**, keyed by puzzle id (`matchingFor === puzzle.id`). Switching puzzle, opening a mini, or closing the drawer (puzzle null) closes it with no extra plumbing; the effect on `puzzle?.id` makes sure reopening the same puzzle later does not reopen the modal. The section only gets a callback. A second state (`matchingBusy`) rather than sharing `childModalOpen` with PuzzleImages, so the two cannot clobber each other.
2. **Button needs the callback**: the section shows the button (and the no-minis hint) only when `onSortOntoMinis` is passed; the drawer always passes it for a top-level puzzle. Keeps the section usable without a panel.
3. **`initialFilter` prop exposed for the test** of "five rows in order" (static markup cannot click a chip). Default `"unplaced"`.
4. **Panes shrink to their rows** (`ScrollArea.Autosize`, max height = viewport less chrome) rather than the hunt panel's fixed height: with 14 answers a fixed pane left half the modal blank (first round of shots).
5. **⋯ menu content**: "Also on…" only when the answer is already on at least one mini and some mini remains (for an unplaced answer it would be the same as a tap); "Take off <mini>" per mini it is on; a divider; Edit; Remove (red, no confirm, as the section). "Also on…" opens a small centred modal listing the minis it is not on, with their Need.
6. **Edit** is a small modal (not inline in the table row), reusing `planEdit` and the section's duplicate question text; Change/Cancel.
7. **Mini row colours**: selected for fill → blue; any answer selected → all minis green (targets). In fill mode, answer rows on the mini → red-1 ("tap takes it off", the hunt panel's remove tone), others green.
8. **Feeds nothing row** shows the count of flagged answers (from `givenRows(p, "feeds_nothing", "")`) in Assigned, as the hunt panel shows a count; it is a target only (no `aria-pressed`).
9. **Expect edit**: an unchanged value (same count and same guess flag) sends nothing — glue, not a rule.
10. **Phone**: rows 10px vertical padding and a larger ⋯ button for thumbs; the bottom sheet marks minis the answer is already on with "(on it)" (information only); the hint goes on its own line under the head.
11. **Phone sheet height**: Mantine 7's `size="auto"` leaves a bottom Drawer full height (its size variable resolves empty), so the sheet sets `styles={{ content: { height: "auto" } }}`. NB the hunt panel uses the same `size="auto"` and so probably has a full-height sheet today; not touched (out of scope), flagged.
12. **Rebuild**: `mutateAsync` with toasts in `.then` so they still show if the modal closes meanwhile; the hook does not toast failures, so the panel toasts the rejection (`notifyError`) once.

## Tap / action → givenTap / op / hook

| Action | Through | Op(s) | Hook |
|---|---|---|---|
| tap answer row | `givenTap(sel, {answer})` | none, or in fill mode `place add` / `remove` | `usePlaceGiven` |
| tap mini row (answer selected) | `givenTap(sel, {mini})` | `place add` or `place only` (move), or none | `usePlaceGiven` (after over-fill check) |
| tap mini row (nothing / fill) | `givenTap` | none (starts / switches / ends fill) | – |
| tap "Feeds nothing" | `givenTap(sel, {feedsNothing})` | `feedsNothing on` or none | `useGivenFeedsNothing` |
| tap "Back to unplaced" | `givenTap(sel, {unplace})` | `clear` or `feedsNothing off` | `usePlaceGiven` / `useGivenFeedsNothing` |
| phone sheet entries | same as the rows above | same | same |
| ⋯ Also on… → mini | direct op | `place add` | `usePlaceGiven` (after over-fill check) |
| ⋯ Take off <mini> | direct op | `remove` | `usePlaceGiven` |
| ⋯ Edit | `planEdit` | – | `useEditGiven` (duplicate → asks again) |
| ⋯ Remove | – | – | `useRemoveGiven` |
| Expect cell | `checkGivenExpectedInput` | – | `useSetGivenExpected` (not ok → red toast with its message) |
| Rebuild tab | – | – | `useRebuildGivenMatching` |
| Done (Filling bar) | sets selection none | – | – |

`shown` for each op = `applyGivenOps(puzzle, ops[0..i]).given_answers`. A negative id is never sent (also `givenTap` never yields one).

## Escape, the modal and the drawer

Mantine 7 listens for Escape on `window` in the capture phase for every open Modal/Drawer, each checking its own `closeOnEscape` at that moment.
- Drawer: `closeOnEscape` is false while the matching modal is open (and, as before, while PuzzleImages has its modal).
- Matching modal: `closeOnEscape={!matchingBusy}`; the panel reports busy while there is a selection, an open ⋯ menu, an expect edit, the over-fill question, the Also-on or Edit modal, or the phone sheet.
- So: first Escape clears the selection (panel's window listener) or closes the inner question/menu/sheet; the outer modal stays. The next Escape (nothing held) closes the modal; the drawer stays. A third closes the drawer.
- The inner ConfirmModal / Also-on / Edit modals and the phone sheet close themselves on Escape as usual. Closing the phone sheet clears the selection.
- Not hand-tested in a browser (no Escape shots); this is from reading Mantine's `use-modal.mjs` and the code.

## Tests

RED (before the panel existed): `npx vitest run src/components/GivenMatchingPanel.test.tsx src/components/GivenAnswersSection.test.tsx` → GivenMatchingPanel.test.tsx failed to import (`Cannot find module './GivenMatchingPanel'`); 2 section tests failed (button / hint missing), 10 passed.

GREEN: same command → 22 passed. `npm test` → 84 files, **1066 passed, 0 skipped** (1053 before + 13 new). `npm run build` → exit 0, type-check clean.

Mutation: default filter changed to `"all"` → "the default filter (Unplaced) lists only the unplaced answer" and "phone layout shows the two tabs" went red; restored.

## Screenshots (`.superpowers/sdd/2026-12-18-given-answers-stage-4/mockup/`, deviceScaleFactor 2)

Script: `mockup/shoot-panel.mjs` (stage 1's harness; puzzle 31 "Fortune Teller's Cards" given 14 answers — 5 unplaced, CHARIOT/FALLING STONE on The Tower, LIGHTNING on Tower+Star, TIDE on Moon+Wheel, HOURGLASS feeds nothing, etc.; The Tower 3 confirmed and full, The Moon 4?, The Star 4 confirmed with room, Wheel/Hermit none; a matching sheet; the three POST routes plus rebuild mocked and kept in the hunt state). No un-mocked calls, no console errors.

- `1-drawer-before.png` — the drawer from the **base commit's own build**: `git archive HEAD frontend` into the scratchpad, `node_modules` symlinked, `vite build` to `/tmp/given4-base-dist`, same data. Only "Add more".
- `2-drawer-after.png` — same, with "Sort onto minis" beside "Add more".
- `3-panel.png` — panel just opened, Unplaced filter, nothing selected.
- `4-panel-all.png` — All: placed rows with their minis, HOURGLASS "Feeds nothing" dimmed.
- `5-answer-selected.png` — SEVEN SWORDS selected (blue), hint "Now tap a mini for SEVEN SWORDS.", minis and Feeds nothing green.
- `6-filling.png` — The Moon tapped first: yellow "Filling The Moon" bar with Done, CRESCENT and TIDE red (tap takes off), others green.
- `7-row-menu.png` — LIGHTNING's ⋯: Also on…, Take off The Tower, Take off The Star, Edit, Remove.
- `8-overfill.png` — SEVEN SWORDS onto The Tower: "Over the expected count … Place anyway".
- `9-expect-edit.png` — The Wheel's Expect open, "3?" typed.
- `10-phone.png` — 390 px full screen, Answers tab.
- `11-phone-sheet.png` — the bottom sheet "Place SEVEN SWORDS" listing the five minis with Need, and Feeds nothing.
- `12-non-organiser.png` — head with "Open matching tab" and no "Rebuild tab".

Not entirely happy with: on the phone the head takes three lines (badges, then link + Rebuild, then the hint) before the tabs — usable, a little tall. On desktop the Answer column is wide and Len/On sit mid-pane when no answer is placed (Unplaced view); fine with placed rows (All view).

## Concerns

1. The hunt Matching panel's phone sheet likely has the same full-height `size="auto"` behaviour fixed here; not touched.
2. Escape sequencing reasoned from Mantine's source, not exercised in a browser; worth a hand check (select an answer, Esc, Esc, Esc).
3. Remove from the ⋯ menu has no confirmation (matches the section). The answer goes at once and the request can be repeated only by re-adding.
4. `.superpowers/` is gitignored, so the shot script and report are not tracked (same as stage 1).

## Fix round 1 (commit 3b5960a7, on 998ac162 + 94776dd4)

### Items

| Item | Done | Where |
|---|---|---|
| IMPORTANT 1: confirm acts on current data | yes | `lib/givenMatching.ts:181` `GivenPending` (a tap with its selection, or an explicit add); `:188` `confirmedOps(pending, p)`. Panel: `Confirming` holds `pending` (no closure); `commit(ops, pending)` stores it `:144`; tap passes `{kind:"tap", sel, tap}` `:154`; "Place anyway" runs `dispatch(confirmedOps(confirm.pending, puzzle))` in the current render `:470` (no second over-fill question; `[]` when the answer/mini is gone, so nothing sent; `shown` from the current puzzle). Also on builds its op with `confirmedOps({kind:"add"…})` and passes the same pending `:481`. |
| IMPORTANT 2: never stuck busy | yes | `:196` `GivenPanelState` (sel, menuFor, sheetOpen, editingExpect, confirmOpen, alsoFor, editing — ids only); `:213` `reconcileGivenPanel` (drops stale pieces, same object when nothing changed); `:226` `givenPanelBusy` (busy on the reconciled state). Panel: state object `:84`; an every-render effect `:91` applies `reconcileGivenPanel` and sets only what changed; `busy = givenPanelBusy(panel, puzzle, rowIds)` `:112`, `rowIds` = the listed rows. |
| A: Escape closes only the inner thing | yes | `escapeBlocked` `:102` (over-fill question, Also on, Edit, a row menu, and also an open expected-count edit); the window listener is not attached while blocked. |
| B: Also on / Edit reconciled | yes | `alsoFor` is now an answer id; both close when the answer is gone (via `reconcileGivenPanel`); the Also on list is `givenAlsoOnMinis(puzzle, alsoFor)` from current data `:481`. |
| C: decisions moved | yes | `givenCanUnplace` `:233` (panel `:119`), `givenAlsoOnMinis` `:242` (menu `:243`, list `:481`), `givenExpectUnchanged` `:251` (panel `:170`). |
| D: fill + answer on a vanished mini | yes | `givenTap` `:73` returns the selection unchanged, no ops. |
| E: pending row, solved badge | yes | `GivenMatchingPanel.test.tsx`: a negative-id row is `opacity:0.5` with no role / tabindex / aria-pressed / ⋯; a solved Oxtail shows a BROTH badge by its name (fixture extended through overrides only). |
| F: rebuild loading across reopen | yes | `api.ts:962` `rebuildGivenMatchingKey(uid)` and `:966` `mutationKey` (two lines: the exported key plus its use; the hook's behaviour is unchanged). Panel `:120` `useIsMutating({ mutationKey, predicate: variables.puzzleId === puzzle.id })` drives `loading`. |

Also: "Take off <mini>" now calls `dispatch` directly (a removal never over-fills, so it has no pending to keep).

### New pure-function tests (`lib/givenMatching.test.ts`, +24)

givenTap fill with vanished mini; confirmedOps: ordinary case = the tap's op, teammate-moved → `only`, vanished answer → `[]`, vanished mini → `[]`, fill mode re-derived (add vs remove), explicit add (normal / already there / answer gone / mini gone); givenPanelBusy: idle, each real case, menu on an unlisted row, sheet with no selected answer, expect edit on a gone mini, selection/Also on/edit for a gone answer; reconcileGivenPanel: keeps, drops, same object; givenCanUnplace; givenAlsoOnMinis; givenExpectUnchanged.

### RED / GREEN

- RED: `npx vitest run src/lib/givenMatching.test.ts` → 22 failed (`confirmedOps is not a function` etc., and the D test: `expected { …(2) } to deeply equal { …(2) }` because givenTap returned a place op for the vanished mini).
- GREEN: `npx vitest run src/lib/givenMatching.test.ts src/components/GivenMatchingPanel.test.tsx src/components/GivenAnswersSection.test.tsx src/api.test.ts` → 135 passed. `npm test` → 84 files, **1090 passed, 0 skipped** (was 1066). `npm run build` → clean (one type error on the first try, "Take off" still calling `commit` with one argument; fixed as above).

### Mutations (restored by editing back; `grep -c MUTATION` = 0 afterwards)

- (a) `confirmedOps` forcing the tap's place op to `add` (the op as it would have been stored) → "a teammate put the answer on another mini meanwhile: now a move (only), not an add" red (1 failed).
- (b) `reconcileGivenPanel` keeping `menuFor` regardless of the listed rows → "a menu whose row is no longer listed is not busy" and "drops what has gone" red (2 failed).
- `git diff --stat` before the commit: only api.ts, GivenMatchingPanel.tsx/.test.tsx, givenMatching.ts/.test.ts.

### Screenshots

3, 5, 6, 7 and 11 re-taken from a fresh build: **pixel-identical** to the approved ones (PIL difference bbox `None` for all five).

### Left open

Nothing from this round. The Escape behaviour is still covered only by the pure functions and reading Mantine's handlers, not by a browser keystroke test (there is no jsdom). The hunt Matching panel's own Escape quirk and its phone sheet height are untouched, as instructed.
