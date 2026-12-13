# Task 7 report

Status: DONE_WITH_CONCERNS

Commits: d8f0843d feat(dashboard): a Minis row in the puzzle drawer; 26d14c49 refactor(dashboard): the Arrange card menu loses Make minimeta and Remove minimeta status.

## Built
- lib/minisRow.ts (pure: summary, canAdd, canDeleteAll) + minisRow.test.ts (6 cases).
- PuzzleDrawer: Minis section before Images; Add mini (inline name box), Delete all minis… (TypedConfirmModal on the puzzle name, trackInToast with the brief's sentences, showSheetWarning).
- MiniPuzzlePanel.tsx: the name box + Add Mini button extracted as exported AddMiniForm and reused by the drawer (nested list behaviour unchanged).
- api.ts: useDeleteMinis, no_minis sentence (below_minis already present); useMakeMinimeta/useRemoveMinimeta removed.
- DragBoard.tsx: two menu items, modal, handlers, props removed; convert-items fragment re-indented. The divider before the convert items stays (still needed).

## TDD
RED: npm test -- src/lib/minisRow.test.ts -> "Error: Cannot find module './minisRow'", Test Files 1 failed, no tests.
GREEN: 6 passed. Full: 75 files, 892 passed, 0 skipped. npm run build OK.

## Pictures (in /tmp/claude-1000/-home-russ-projects-puzzbot/c5dc14e4-3b09-4868-ba62-e749913585fa/scratchpad/minis-row/pics, page at /tmp/claude-1000/-home-russ-projects-puzzbot/c5dc14e4-3b09-4868-ba62-e749913585fa/scratchpad/minis-row/index.html)
before-/after- x: minis-organiser-desktop, minis-member-desktop, minis-organiser-phone, minis-member-phone, plain-organiser-desktop, plain-organiser-phone, mini-organiser-desktop, mini-organiser-phone. Harness printed no unmocked /api calls or console errors. No fixture or shoot.mjs change; probe script deleted. After pictures were built from the final tree (both commits); Delete-confirm and Add-mini-open states were not photographed.

## grep -rn -i minimeta frontend/src (remaining)
is_minimeta uses aside: api.ts friendly-error sentences (lines 96,139,167,247) and api.test.ts mirrors; deleteRound.ts:135 + test; MetaBadge.tsx (MINIMETA badge, comments) + test; PuzzleRowActions.tsx:112 tooltip. None is a menu item.

## Concerns
- Deleted-count toast uses "1 mini" singular for one; plural verbatim as the brief.
- Add mini is hidden in archived hunts (editable false), like other drawer edits.
- Component behaviour (modal/toast wiring) is inspection-only; only the row decisions are unit-tested.
