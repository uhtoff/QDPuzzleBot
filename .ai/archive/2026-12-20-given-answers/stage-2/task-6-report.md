# Task 6 report
Changes: frontend/src/types.ts (GivenAnswer.placed_on?, MiniPuzzle.given_expected?/given_expected_confirmed?), frontend/src/lib/matching.ts (givenCount, ~line 110), frontend/src/api.ts:779 (temp add items get placed_on: []), tests in matching.test.ts (3 tests, Python cases) and api.test.ts (2 tests, two answers: one on mini 11, one on none).
Cache before: edit already spread `{...g}` so placed_on was kept; add built objects without placed_on (now []); onSuccess uses the server list as is (unchanged).
Tests were written alongside the implementation (no separate RED run); proved by mutation instead: givenCount counting every answer -> 3 matching tests red; removing `placed_on: []` from the add -> api add test red. Both restored.
Result: targeted run 158 passed; npm test 982 passed (81 files), 0 skipped; npm run build ok.
No concerns.
