# Task 6 report

Implemented: matching.ts `miniTotal`, `effectiveExpected`, minis in `groupCount`, `expectMinimum`, `checkExpectedInput` (parse moved from MatchingPanel), `memberBadge`; MiniCountBadge takes `group` + `puzzles`; BoardGroup.tsx / PuzzleTable.tsx find the row's target group from `detail.board` (map target_puzzle_id -> group) and pass `panelPuzzles(detail.board)`; MatchingPanel Expect editor uses checkExpectedInput (refused with a notification, no server call; clearing returns the worked-out number); api.ts `below_minis` -> server `message` or generic sentence.

Payload check: MiniPuzzle extends Puzzle, so answers/solved/expected_answers(_confirmed) exist. No payload change.

## RED (before implementing)
`npm test -- src/lib/matching.test.ts`: 19 failed | 96 passed (115); e.g. `TypeError: memberBadge is not a function` and the same for miniTotal/effectiveExpected/checkExpectedInput.
GREEN: 115 passed.

## Numbers (same as task 5)
no minis (1,0,null,null); example C (4,2,6,0); one mini exp 2 -> 6 and miniTotal 6; + feeder 7; guesses; stored 8 -> (0,5,8,3), 8 guess; mini exp3 w/1 -> (1,2,3,0); a(1,none)+b(3,1 in) -> (1,3,4,0); solved mini exp 3 w/1 -> pending 0; X (1,1,2), O (3,0,3), mini_total X 2.

## Mutations
- Mini pending set to 0 -> 5 tests red (example C, hand-set, mini exp 3, two-minis, groups X/O). Restored.
- Badge total = minis only -> "promoted (example C)" red. Restored.

## Readers of Expect/Need
Only `groupCount` read `g.expected_feeding_answers` directly (now via effectiveExpected). Everything else goes through groupCount: huntTotals (matching.ts, used by MatchingPanel and DragBoard), overfillFor/overfillPrompt, Metas table, mobile drawer in MatchingPanel. No separate badge reader.

## Final
`npm test`: 74 files, 878 passed, 0 skipped (was 856+). `npm run build` ok.
Pre-existing test changed: PuzzleTable.sort.test.tsx stub detail gains `board: []`; assertions unchanged.

## Decisions / concerns
- memberBadge returns {solved,total} as briefed; tip wording picks "(minis and feeders)" whenever the parent is a group's target (even with zero feeders). The badge excludes the parent itself as a feeder; Python `effective_expected` includes a self-feeding target in its count, and TS mirrors Python exactly there.
- matchingFixture.ts unchanged: the only consumers are vitest tests; I found no mocked-dashboard consumer in the worktree.
- "Refused in place" is a red notification with the server's sentence and the editor closing, as the existing junk-input path does; no input-level inline error.

## Fix round 1
1. `expectEditAction(g, puzzles, text)` in matching.ts: unchanged text (vs what the editor shows) -> none; cleared with nothing stored -> none; else save. `saveExpected` returns early on none. RED: 5 expectEditAction tests failed (function missing).
2. `miniBadges(board)` computes per-puzzle {solved,total,feeders} once (useMemo on detail.board) for puzzles with minis only. BoardGroup/PuzzleTable rows get primitive props `miniSolved/miniTotal/miniFeeders` (0 for no minis), so a memoised row's props are unchanged across board events unless its own numbers change. MiniCountBadge now takes those numbers. Tested at lib level (miniBadges: no entry for plain puzzles; equal numbers from a new board array). RED: 2 failed.
3. Tip "(minis and feeders)" only when feeders > 0; test promoted + five minis + no feeders -> "3/5 minis solved". memberBadge now also returns `feeders`. RED: 3 memberBadge tests failed on the new field.
4. Comment at memberBadge on leaving out the parent; duplicate `../types` import in PuzzleTable removed.
Result: `npm test` 74 files, 886 passed, 0 skipped; `npm run build` ok. (An editing slip truncated matching.ts mid-round; restored from HEAD before the run above.)
