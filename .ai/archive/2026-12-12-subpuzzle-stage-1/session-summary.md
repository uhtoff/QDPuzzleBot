# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot
Started: 2026-12-11
Status: complete — subpuzzle stage 1 LIVE 2026-12-12 (main a27e3f86, staging 58edcf88); archived the same day

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `bridge-cse_01AJEeoi9piszC6RACrXj71i` (worktree-bridge-cse_01AJEeoi9piszC6RACrXj71i, 1 ahead of main) — last commit 2026-12-11 14:06: fix(dashboard): empty evidence note shows a clickable "Add note…" placeholder
- `bridge-cse_01AJEeoiUeogGSTSb4d3RJyX` (worktree-bridge-cse_01AJEeoiUeogGSTSb4d3RJyX, 6 ahead of main) — last commit 2026-12-12 15:38: docs(guide): sorting the puzzle lists
- `one-kind` (one-kind-matching, 1 ahead of main) — last commit 2026-12-11 20:51: docs(plans): point 5 commit ids after the rebase; pushed to staging
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `subpuzzle-stage-1` (0 ahead of main) — last commit 2026-12-12 08:28: docs(plans): stage 1 hand-test script follows the review (S1-S6)
<!-- /worktree-census -->

## Goal

"One kind of puzzle": a mini becomes an ordinary puzzle with a `subpuzzle` tag onto its
parent's group. Design is approved; build it in four pushes. Next up: stage 1.

## Current status

- STAGE 1 IS BUILT (2026-12-12), built on branch `subpuzzle-stage-1`, merged
  into staging and pushed (origin/staging a67e9350). Not on live. Full suite 5,475 passed; ruff clean; basedpyright 0.
- Built subagent-driven; every task reviewed; whole-branch review + one fix round, re-review
  clean. Ledger with every ruling: `.superpowers/sdd/2026-12-11-subpuzzle-tag-stage-1/progress.md`
  in that worktree (gitignored; delete after merge).
- Differs from the approved plan in two places (both in the plan as Task 6, and noted at the
  top of the spec): a hidden group's `category_id` is NULL, not the parent's channel id (user approved
  2026-12-12: "Happy with the empty home"); and
  promote / convert-back / target-swap of a puzzle with minis are handled in stage 1 (user
  chose "the hidden group becomes the visible one", 2026-12-12).
- Migration 078 changed after the user's dry run (statement 1 writes NULL; statement 3 picks
  the visible group first and skips already-tagged minis): the dry run on copies of live and
  test must be repeated before any push.
- Hand-test script: `docs/PLANS.md`, "Stage 1: to check on test" (on the branch). Not run.
- Statement 3's MySQL 8.0 validity is by reading only; CI is the proof.
- Stages 2, 3a, 3b have no plans yet. Notes for the stage 2 plan are in `docs/PLANS.md` and
  the ledger.

## Final decisions (beyond what the spec records)

- Migration 078's `Minimeta` group uses the parent's channel id as `category_id`
  (`tag_group.category_id` is UNIQUE; 0 failed on the live copy).
- `rollups` re-pointing moved from stage 1 to stage 2's migration; the plan's Task 1 commit
  corrects the spec's Stage 1/Stage 2 bullets.
- Migration 078 dry-ran clean on copies of live (9 parents, 72 minis) and test (4 parents,
  9 minis) on 2026-12-12: all three pre-flight queries empty, check query empty, re-run a no-op.
  Re-run on a post-testing copy of the test database (`puzzbot_new_test`) the same night:
  6 parents, 12 minis, pre-flight empty, 6 groups + 6 + 12 tags, check empty, re-run a no-op.
  That copy also showed no stray `additional_sheets` rows after the mini deletions (only the
  orphan "Scratch (Child Two)" tab in the Point Five parent's file, for the user to delete).
  The user said they would delete the two scratch hunts ("Point One", "Point Five") afterwards,
  which removes that tab and two of the six parents; hunts 21, 22 and 51 on test still have
  parents with minis for the stage 1 checklist.

## Rejected approaches

- Keeping `parent_puzzle_id` as the record and deriving the tag (user, 2026-12-11).
- Two pushes instead of staged (conversion would be first exercised by code depending on it).
- Storing the hidden group as type `Metapuzzle` (visibility is a choice someone makes, so it
  is stored: type `Minimeta`, the user's suggestion).

## Next steps

STAGE 1 IS LIVE (2026-12-12): main a27e3f86 == staging 58edcf88, pushed by the user. Live
post-check: both CHECK queries empty, 9 hidden groups / 72 subpuzzle tags / 72 minis. The
push also took 076 (hunt sheet threads), 077 (team name) and points 1 and 5 to live.
Next free migration: 079. One local docs commit on staging records this (unpushed; a push
is a deploy, let it ride with the next real push).

1. Write the stage 2 plan (spec section "Stage 2"). Notes for it: docs/PLANS.md (stage 1
   block), the spec's "From the live data", and the build ledger in the stage 1 worktree
   (.superpowers/sdd/…/progress.md, gitignored: harvest before removing the worktree).
2. Tidy, on the user's word: remove worktree + branch `subpuzzle-stage-1` (merged) after
   harvesting the ledger's stage 2 notes; decide on the `one-kind` worktree.
3. Offer to archive .ai/active (stage 1 is done; stage 2 is a new task).

## Open questions

See `open-questions.md`.

## Working notes for whoever picks this up

- The user hand-tests from another machine and replies with screenshots, often with no text.
  Read them against the checklist and say which checks each one settles.
- The local DB account cannot CREATE DATABASE. To try SQL against a dump, load it into
  `puzzlebot_test` as `zz_`-prefixed tables (strip CONSTRAINT lines, rename the tables) and
  drop them afterwards. Dumps hold solver notes: delete them when done and say so.
- Worktree `.claude/worktrees/one-kind` (branch `one-kind-matching`) holds the points 1/5
  work, since rebased onto staging and pushed. It still has untracked `.ai/active/` notes and
  two mock-up patches. Whether it can be removed is the user's call; harvest before deleting.
