# Task 4 report
Commit a286c876. Implemented: evidenceUsed.ts (isEvidenceUsed, solvedPuzzleIds incl. nested minis, withEvidenceUsed), EvidenceItem.used, useSetEvidenceUsed (optimistic, rollback+notifyError, invalidate), EvidencePanel: "Show used" Switch (default off), dimmed (0.55) used rows, "Mark used"/"Mark not used" icon, "Follow puzzle solved" second icon when used !== null, adjusted empty message when all rows are used.
Tests: evidenceUsed.test.ts (4 spec examples + solvedPuzzleIds + withEvidenceUsed); EvidencePanel.used.test.tsx (static markup w/ seeded cache: default hiding, aria-labels; hook tests: optimistic write + PATCH {used} body, rollback on 400).
RED: first run failed "Cannot find module './evidenceUsed'". GREEN: 9 tests pass. Mutation: neutralising the rollback line turned the rollback test red (my first version was vacuous and was fixed), restored.
Full suite: 86 files / 1119 tests pass; npm run build OK (fixed two test fixtures needing `used: null`: overlay/pickerImages.test.ts, stripItems.test.ts).
Mocked: nothing in the api module; stubbed global fetch and document (node env, no jsdom).
Concerns: no DOM env/testing-library, so the click-toggles-Show-used and click-Mark-used-row-disappears interaction is not driven in a browser; covered by the pure filter via seeded-cache markup + hook cache test. Not covered by e2e (fakeApi returns [] for evidence).
