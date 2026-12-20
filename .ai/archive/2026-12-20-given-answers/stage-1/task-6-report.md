# Task 6 report (UNCOMMITTED, awaiting mock-up answer)

## Built
- `frontend/src/lib/given.ts`: parseGiven, givenKey, duplicates, withoutDuplicates (mirror bot/core/given.py; RangeError past 200; line splitting matches Python splitlines; the   escape was decoded by the tool layer once, rewritten and verified with od -c), plus planAdd (empty/send/ask) and editRepeats.
- `frontend/src/api.ts`: withGivenSet, addGivenOptions/editGivenOptions/removeGivenOptions (+ useAddGiven/useEditGiven/useRemoveGiven), friendlyError lines for given_duplicates, given_duplicate, given_on_mini, too_many_given (max), given_not_found, bad_given. Optimistic: show at once on every column copy of the puzzle, restore only that puzzle's list on failure, settle on the server's list, then refetch.
- `frontend/src/types.ts`: GivenAnswer, optional Puzzle.given_answers (older extension unaffected).
- `frontend/src/components/GivenAnswersSection.tsx`, mounted in PuzzleDrawer.tsx after the Minis block, before Images, keyed by puzzle id, only when `!parent`. The section also returns null when `given_answers` is absent (a mini).
- Design: no list = one quiet subtle "Add given answers" button (no divider/box). With a list = divider "Given answers (45)", chips (AnswerChip styling) wrapping in a ScrollArea.Autosize mah=150 (the drawer's Notes uses the same pattern), "Add more". Chip tap opens a menu: Edit / Remove (no hover, no Alt). Edit = inline input + Change/Cancel. Paste = textarea "One per line, or separated by commas" + Add/Cancel. Duplicates question names the repeats: Add all / Add without duplicates / Cancel. 409 given_duplicates reopens the same question with the server's list; a refused add restores the paste text. Read-only (archived hunt): list shown, no controls; nothing if empty.
- Plain Textarea used for the paste, not NameListField (that is a single-name/several-names toggle; wrong shape).

## Tests (RED then GREEN)
- RED: `npx vitest run src/lib/given.test.ts` -> "Unterminated regular expression"/missing module, no tests; `npx vitest run src/components/GivenAnswersSection.test.tsx` -> "Cannot find module './GivenAnswersSection'". planAdd/editRepeats tests were added with their implementation in the same step (their RED was not observed separately).
- GREEN: given.test.ts 17 passed; GivenAnswersSection.test.tsx 8 passed; api.test.ts adds 1.
- Mutation check: disabling the restore-on-error line in api.ts turned 2 tests red (failure restore, remove restore); restored.
- `npm test`: 81 files, 965 passed, 0 failed, no skipped reported. `npm run build`: clean (tsc + vite).
- Constraint: there is no jsdom/testing-library, so the six brief tests that click through the UI are done at the mutation-cache level (real fetch stubbed, cache read before the request resolves) plus static markup for mini/empty/count. The component's own click wiring (open paste box, Add all/skip buttons, edit Change button, the toast calls) is inspection + screenshot verified only; toasts are notifyError in the component's onError, not asserted.

## Files changed (all uncommitted)
M frontend/src/api.ts, api.test.ts, types.ts, components/PuzzleDrawer.tsx
A frontend/src/lib/given.ts, given.test.ts, components/GivenAnswersSection.tsx, GivenAnswersSection.test.tsx
`frontend/node_modules` is a symlink to the main checkout's (gitignored), left in place. Built SPA for the shots is in the scratchpad (not the repo).

## Screenshots
Folder: `.superpowers/sdd/2026-12-17-given-answers-stage-1/mockup/` (script: `shoot-given.mjs` there, drives ops/guide-screenshots fixtures; drawer of "Cotton Candy Colours", 2x scale)
1-before.png (fixture without the `given_answers` field: section hidden, i.e. the old drawer), 2-empty.png, 3-many.png (45), 4-paste.png, 5-duplicates.png (paste repeats EMBER, ARIEL), 6-phone.png (390px), 7-chip-menu.png (extra: Edit/Remove menu).

## Concerns
- Step 1's "served on the LAN" was replaced by PNGs as instructed; nothing is being served.
- Edit on a chip shows the answer upper-cased optimistically; server stays authoritative.
- Section sits after Minis; position is the user's call.

## Fix round 1
Changed:
- `lib/given.ts`: new pure `planAddChoice(existing, text, "first"|"all"|"skip")` -> `{nothing}|{ask, items}|{send:{text,duplicates,shown}}` and `planEdit(rows, id, text, confirmed)` -> `{unchanged}|{ask}|{send:{answer,confirm_duplicate}}`. The component (`GivenAnswersSection.tsx`) now only forwards their results: Add button = "first", "Add all" = "all", "Add without duplicates" = "skip", edit Change = planEdit(.., true).
- `api.ts`: temp ids from a module-level decreasing counter (`--tempGivenId`); `notifyError` moved into `givenOptions` onError (rollback + one toast); the per-call callbacks in the component no longer toast, they only reopen UI.
- Tests: `given.test.ts` gains planAddChoice (6) and planEdit (5) tests with 2-4 item pastes, order and mapping asserted; `GivenAnswersSection.test.tsx` now takes duplicates/shown/confirm_duplicate from the planners, plus a test that two adds in flight get distinct temp ids.
Commands: `npx vitest run src/lib/given.test.ts src/components/GivenAnswersSection.test.tsx src/api.test.ts` -> 3 files, 53 passed; `npm test` -> 81 files, 977 passed, 0 skipped; `npm run build` clean.
Mutations (each restored by editing the line back, diff vs backup empty):
1. skip branch sending `"all"` -> 2 red (given.test planAddChoice skip; component skip test).
2. planEdit `confirm_duplicate: false` always -> 2 red (planEdit Change test; component edit test).
3. planEdit never asking (`&& false`) -> 1 red (planEdit ask test).
Not covered (no DOM): that the buttons are wired to the right planner choice; that the toast fires once. Both inspection only.

## Fix round 2
- `api.ts`: new exported pure `givenErrorToasts(e)`: false only for an ApiError with slug `given_duplicates` or `given_duplicate`; the hook-level onError still rolls back but calls `notifyError` only when it is true.
- Tests (`api.test.ts`): the two slugs do not toast; given_not_found, answer_too_long, too_many_given and a TypeError network failure do.
- Mutation: `return true || ...` (always toast) -> 1 red (the "quiet" test); restored by editing back, 18/18 green.
- Minor: grep found `planAdd` used only by its own tests (and its `AddPlan` type); deleted both and its 3 tests. `editRepeats` is still used by planEdit.
- Commands: vitest on the three files -> 52 passed; `npm test` -> 81 files, 976 passed, 0 skipped (977 - 3 planAdd tests + 2 new); `npm run build` clean.
