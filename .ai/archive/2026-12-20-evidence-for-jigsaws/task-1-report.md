# Task 1 report

Implemented: stripItems keeps evidence with an image whose source OR target is this puzzle (once each, by created_at); evidenceSourceLabel moved to lib/stripItems.ts (EvidencePanel imports it); pickerImages(own, evidence, puzzleId) labels attached pieces "Evidence from <source>", numbering only pieces taken from here; EvidenceThumb takes puzzleId, attached pieces get title "Evidence from <source>" and no delete button (mark-up open still works; postTarget lookup via evidenceItems.find unchanged).

TDD: RED `npx vitest run src/lib/stripItems.test.ts src/lib/overlay/pickerImages.test.ts` -> 4 failed | 14 passed (keeps attached, ordering mix, both picker label tests). GREEN: 18 passed.
Full suite: 84 files, 1107 tests passed, no skips. `npm run build` exit 0.
Extra tests beyond brief: mixed ordering by created_at (3 items), picker numbering with attached item first.
Not tested: EvidenceThumb no-remove-button (no component test; inspection only). The brief's `npx vitest run src/components` is covered by the full run.
Self-review: no concerns. Note an intermediate tsc error (my replace also hit SortableThumb) was caught by build and fixed.
