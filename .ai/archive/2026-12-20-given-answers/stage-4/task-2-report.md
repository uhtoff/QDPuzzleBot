# Task 2 report
Built frontend/src/lib/{givenMatching.ts, givenMatchingFixture.ts, givenMatching.test.ts} (54 tests). No existing file changed.

## givenTap transition table (sel, tap -> sel, ops)
Answers: tap on a missing or negative-id answer -> unchanged, no ops (all selections).
- none, answer -> answer(id); none, mini -> fill(mini) (missing mini: unchanged); none, feedsNothing/unplace -> none, no ops
- answer(x), same answer -> none; answer(x), other answer -> answer(other)
- answer(x), mini: x missing/negative or mini missing -> unchanged; x on that mini only -> none, no ops; x on no mini or flagged -> none, place add; otherwise (other minis, or that mini plus others) -> none, place only
- answer(x), feedsNothing: already flagged -> none, no ops; else -> none, feedsNothing on
- answer(x), unplace: flagged -> feedsNothing off; placed -> clear; otherwise no ops; selection none
- fill(m), same mini -> none; fill(m), other mini -> fill(other)
- fill(m), answer: on m -> remove; else place add (flagged too); selection stays fill
- fill(m), feedsNothing/unplace -> none, no ops

## RED
First run: import error (module absent). Then with givenTotals stubbed to ignore needs: 1 failed | 53 passed ("sums positive needs, over-filled adds nothing and subtracts nothing").
## GREEN
givenMatching + matching tests: 2 files, 182 passed. npm test: 83 files, 1039 passed, 0 skipped. npm run build: OK.
## Mutations (each restored)
(a) move sent as "add": 3 red (answer on another mini + mini; answer on that mini and others; tap then apply).
(b) givenOverfill ignoring confirmed: 1 red ("a guess: null").
(c) stillNeeded summing negative needs: 1 red ("sums positive needs...").
## Concerns / choices
- applyGivenOps drops mini ids that are not minis only when it writes placed_on (place/remove); untouched answers keep theirs.
- givenHint uses reconcile, so a vanished selection gives the none hint.
