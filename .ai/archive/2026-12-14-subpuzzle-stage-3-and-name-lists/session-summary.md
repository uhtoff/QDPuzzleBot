# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/subpuzzle-stage-3
Started: 2026-12-13
Status: finished — everything built 2026-12-13/14 is live (main 407566ba, tree == staging b8981ec8)

## Goal
Subpuzzle stage 3 (remove the old record of a mini) plus three deferred mini fixes; then,
as the session went on: rule 9, a review of the mini changes, name lists, two name rules.

## What shipped (all live, all recorded in docs/PLANS.md)
- Stage 3a (code) and 3b (migration 080: parent_puzzle_id and the Mini/Minimeta types gone).
  Live as main 1108847e then 7e83dc51. Next migration 081.
- !solve_mini / !unsolve_mini / !delete_mini lock fixes; group delete and convert redraw
  minis' clue tables once; web payload key parent_puzzle_id renamed mini_of.
- Rule 9 (Discord half): a removal by hand moves the channel out of the group's category.
- Review findings 1-4: one-statement tag move and rehome-before-unlink; dropped mini row on a
  failed teardown; failed thread takes the mini back; the mini lock rule
  (locks.with_minis_lock_ids).
- Name lists: `!p`, `!add_mini`, group commands take `A, B, C` with a confirm prompt; quotes
  keep a name together; dashboard several-names box (one per line, Shift+Enter).
  Design: docs/superpowers/specs/2026-12-13-name-lists-design.md.
- Duplicate-name check ignores minis; minis of ONE puzzle must have distinct names.

## Final decisions (user)
- Badge stays MINIMETA. Capstone glyph mismatch after a clue link: left alone.
- Mini lock rule: whatever changes or deletes a mini holds the mini's lock; parent's only
  for adding. Bulk deletes take all locks in one acquisition.
- A list is always confirmed; the prompt offers the whole line as one name; quotes also work.
- Keep the duplicate rule between ordinary puzzles (it stops two people adding one puzzle).

## Open, unscheduled
- Cap of 20 names per line is a guess.
- Group delete / convert paths do not hold minis' locks.
- Dashboard NameListField and the three forms' wiring have no automated test.
- Sheet presence is live but its own hand-test and the extension release are still pending.
- Local test DB (puzzlebot_test) has 080 applied: worktrees older than stage 3a fail tests.

## Next steps
None for this task. Branches name-lists and subpuzzle-stage-3 are fully merged into staging.
