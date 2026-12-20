# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/given-answers-1
Started: 2026-12-17
Status: ready for handoff — docs(guide): minis stay with their puzzle, each mini's own table, and every dashboard picture regenerated @ 22b9e882

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `puzzbot` (staging, 0 ahead of main) — last commit 2026-12-20 00:47: fix(sheets): a matching tab read from the database counts when placing a mini's tab
- `bridge-cse_01AJEeohqn2GJuSZpC6RWfHn` (worktree-bridge-cse_01AJEeohqn2GJuSZpC6RWfHn, 0 ahead of main) — last commit 2026-12-20 00:34: test(answers): normalise ids as whole numbers, longest first
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `subpuzzle-stage-3` (name-lists, 0 ahead of main) — last commit 2026-12-14 13:56: archive: wrap session — subpuzzle stage 3 and name lists
<!-- /worktree-census -->

## Goal
Given answers (docs/superpowers/specs/2026-12-17-given-answers-design.md, approved 2026-12-17): a puzzle hands out a
list of answers that solvers sort onto its minis ("meta menagerie" puzzles). Four stages, all built.

## Current status
Stacked branches in this worktree, each built subagent-driven with per-task reviews, a final whole-stage review and a
fix wave. NOTHING merged, NOTHING pushed, NOTHING hand-tested. Stage 4 is 40 commits on top of local staging (82eb6ac0); the
browser-test branch `given-answers-e2e` is 48; the flicker fix is on `given-answers-flicker`, stacked on that.
- Stage 1, the list: `given-answers-1` @ 46ca695c. Migration 081 (puzzle_answers.given).
- Stage 2, placing on minis (Discord, routes, payload): `given-answers-2` @ 69100bc1.
- Stage 3, the puzzle's matching sheet tab: `given-answers-3` @ 4a49c129. Migration 082 (additional_sheets.given_matching).
- Stage 4, the dashboard dialog + "Rebuild tab": `given-answers-4` @ head (see `git log -1`).
Gates at the stage 4 head: pytest 6173 passed, ruff clean, basedpyright 0 errors, npm test 1093 passed / 0 skipped, build ok.
Plans: docs/superpowers/plans/2026-12-17-given-answers-stage-1.md and 2026-12-18-given-answers-stage-{2,3,4}.md.

## Browser tests (added after stage 4; user 2026-12-18: "Please add Playwright as a dev dependancy")
Branch `given-answers-e2e`, stacked on `given-answers-4` @ ec654231. Playwright 1.61.1 (pinned to the cached chromium 1228) and
@types/node are dev dependencies of `frontend`; `npm run e2e` (from `frontend/`) builds the SPA and runs the dialog's tests
against a stateful fake API in `frontend/e2e/`. Files are `*.e2e.ts` so vitest ignores them. Local only, not in CI.
Commits so far: e64b6bcf (tooling), bc08ad2a (fix: Given answers section duplicated in the drawer, same React key as
PuzzleImages), a47af923 (fix: one Escape closed two layers; listener now capture phase), be8d20a8 (56 tests).
Then 1e972ce6 (the feature's own dialogs have a named "Close" button), 01d240f5 (Escape tests wait out exit transitions; the
fake echoes a board push after each write, as the server does), c946a38f (PLANS: what the browser tests do and do not cover),
957e1d66 (last bare "still open" assertions converted). Head 957e1d66: 57 tests, about 40 s, reviewed and re-reviewed clean.
Nothing in flight.
FOUND by the board echo, NOT fixed, the user's call: with two placements in flight, the first reply's board push makes the
page refetch and the SECOND answer drops back to unplaced until its own reply arrives; it settles correctly, nothing lost.
Rare at human tapping speed, more likely for US teammates (longer round trip). Smallest fix (about 5 to 8 lines): api.ts
exports "given writes in flight for this hunt"; HuntBoard's board-event handler skips its hunt invalidate while that is
above 0 (the last onSettled already refetches). It also eases the board-push load for the tab doing the tapping.
Ledger: .superpowers/sdd/2026-12-18-given-answers-e2e/progress.md.
For the user (observed, not changed): a 500 with no error slug toasts just "500" (friendlyError fallback in api.ts);
Mantine dialog X buttons have no accessible name app-wide; two Escapes within one frame act as one; a phone tab switch
saves a half-typed Expect. Decide later whether `npm run e2e` goes into CI.
The worktree's frontend/node_modules is now a real `npm ci` install (no longer a symlink). `pipenv run` works here now
(venv on Python 3.13; 3.12 is installed via uv but unused by this venv).

## 2026-12-18 later: stages 1-4 + flicker fix MERGED to staging and PUSHED (d869e18f); test site deployed, 081/082
## applied, post-checks passed, CI green. The user tried it on test.

## STAGE 5 (a mini's own table of its given answers) — BUILT on branch `given-answers-5`, see `git log -1`. NOT merged/pushed.
User, on test, 2026-12-18: "The minis aren't getting tables with the matched givens". Design: the LAST SECTION of
docs/superpowers/specs/2026-12-17-given-answers-design.md (rules + examples J-P, all confirmed by the user; minis-first
case: option 1, they shift once when the givens arrive). Migration 083 (`puzzles.given_ready`), applied to the local test DB.
Built: GoogleSheets `_own_table_header/_own_table_kw`, `ensure_given_table`, `render_given_table`, `_header_shift` reads the
flag; `matching.given_mini_rows`; service `_refresh_given_mini_tables` (last step of the matching refresh, always run),
`create_mini` makes a mini ready when its parent has givens; store `mark_given_ready` (the flag's only writer).
Gates: pytest 6203, ruff, basedpyright 0. Independent review done; its six findings fixed (flag read back as int, flag
saved before rows, minis done despite tab errors, stale commit cannot clear the flag, docstring, compact double-insert).
NOT covered by automation: a real spreadsheet. Hand-test script: docs/PLANS.md "Given answers, stage 5: to check on test".
CODEX REVIEW 2026-12-18 (/tmp/puzzbot-given-answers-review-2026-12-18.md), five findings, all checked true, user
decided each: (1)+(2) mini table now Answer / Length / Notes filling the band, new rows INSERTED at their list place
(reconcile_table in_order + table_reconcile.place_in_order), never written over cells; (3) the board-refetch rule
enforced once in api.ts fetchHuntBoard (third patch to that decision: do not add trigger guards); (4) a given answer on
the list twice gets a Discord reply (DuplicateGiven), not the group path; (5) NOT built, user agreed to leave it.
Gates after: pytest 6213, ruff, basedpyright 0, npm test 1100, build, tsc e2e, e2e 59. These fixes were NOT re-reviewed.
UNVERIFIED AGAINST REAL SHEETS: insertRange across a native Table's width (stage 5 hand-test check 2).
Owed: merge to staging, pre-flight 083 on test (header of the migration), push, hand-test; then live with 081-083.
Also still owed from before: the stage 1-4 hand-test scripts, the guide's text/screenshots for given answers.

## STATE AT 2026-12-18 evening: everything is on staging and the test site (f8da88b1, incl. the !givens alias);
## migrations 081-083 applied on test; CI green at 2792ab5a. NOT live.
Hand-tests (user): stage 1 all pass; stage 2 checks 1-11 pass; stage 5 tables + rebuild confirmed working on test.
LATER 2026-12-18: the remaining checks were rewritten as ONE run, parts A-I, 43 checks: docs/PLANS.md "Given answers:
what is left to check on test, in one run" (local staging 0a9327a6, docs only, NOT pushed). User: "All passing to E2"
(parts A-D and E1-E2; whether optional D8 phone / D9 stopped-bot were done was not said). LEFT: E3-E5, F, G, H, I.
(superseded list follows) REMAINING for the user at a keyboard: stage 2 checks 12-13, stages 3 and 4, stage 5 checks (2: a later answer sorts above
an earlier one; 5: solve/unsolve a ready mini). A LAN page of the scripts was served from the session scratchpad on
port 8765 (not committed; rebuild from docs/PLANS.md if wanted).
Then live: pre-flights for 081, 082, 083 on puzzbot_new; the user pushes main (agents cannot). Guide text/screenshots owed.

## 2026-12-20: HAND-TEST RESULTS (user): parts A-F, H and I of the one-run script all pass (I3 check-2a.sh clean);
## H1 found minis' tabs landing between the main tab and its matching tab. Part G also passes (user, later the same day): the whole A-I script has passed.
## FINAL STATE, 2026-12-20 (archived by /oktoclear). The task is finished.
LIVE = main 70eaff14 (tree == staging 1b1bba3c): given answers stages 1-5, a puzzle and its minis stay together, and
another session's evidence-for-jigsaws work; migrations 081-084 applied, post-checks clean.
ON STAGING AND THE TEST SITE, NOT YET LIVE (staging 22b9e882, CI green): 36554b83 the start-up check that carries
stranded minis home (sync_stranded_minis), and 22b9e882 the user guide update (text + every dashboard picture
regenerated, two new for given answers). No migration: shipping them needs no pre-flight, only a ship commit
(git commit-tree staging^{tree} -p main -p staging, update-ref main) for the user to push.
Hand-tests: the one-run script parts A-I and Part J (docs/PLANS.md) all passed on test.
LEFT: ship those two commits to live when the user asks; remove the worktree `given-answers-1` and the merged
branches given-answers-1..5, -e2e, -flicker, minis-with-parent, matching-flag, stranded-minis (all merged into staging);
a stray copy of a tab can be left if a restart lands mid-copy (not detected, delete by hand).
The body below is the session's running log, newest first, kept as the record.

## 2026-12-20: SHIPPED TO LIVE. main 70eaff14 (tree == staging 1b1bba3c), pushed by the user; migrations 081-084 applied
## on puzzbot_new; post-checks clean and row counts unchanged. All of Part J passed on test before the ship.
## This task is DONE. Left over: (1) guide text + screenshots for given answers; (2) a start-up check for minis stranded
## by a restart during sync_minis_side (offered, not agreed); (3) archive this .ai/active and the given-answers plans,
## and remove this worktree and its merged branches, when the user says so.

## 2026-12-20 LATER: `minis-with-parent` rebased, merged and PUSHED (staging fd7e9114), then a follow-up fix 1b1bba3c
## (extra-sheet flags are bools when read from the DB: the matching tab was not being recognised, J1 failed on test).
## User on test: J3, J4 pass; J5 failed once because my second push restarted the bot mid-carry, then passed on a
## clean run: "all the tabs stay together so excellent". J1, J2, J6, J7 then all reported passing: ALL of Part J has passed on test.
## KNOWN WEAKNESS, offered to the user, NOT built, awaiting a clear yes: a restart during sync_minis_side strands minis
## until the next solve/unsolve in that family; proposed fix = a start-up check that carries wrong-side minis over.
## Do not push while the user is hand-testing: every push restarts the test bot.

## NEW WORK, branch `minis-with-parent` (this worktree), COMMITTED (see `git log -1`), NOT merged or pushed. Independent
## review done; its findings fixed (extra sheet side, minis' Feeds links after a move, block-aware tab placement,
## solved minis at the end of the block as in a files hunt). Gates: pytest 6294 (28 new), ruff, basedpyright 0;
## 20 mutations caught. Hand-test: docs/PLANS.md Part J, unrun. Legacy wrong-side minis heal at the next solve/unsolve
## in their family (reconcile does not call sync_minis_side). Original note:
A puzzle and its minis stay together in a tabs hunt as in a files hunt (user, 2026-12-20). Mini solve/unsolve marks the
tab in place (cog mark_solved_in_place / mark_unsolved_in_place); the parent's solve/unsolve carries the minis' tabs
(service sync_minis_side, background, one mini lock at a time; cog move_tabs_to_side); new minis' tabs are made beside
the parent after its extras (mini_insert_index counts the parent's extras; create_mini uses it for tabs hunts). No
migration. Tests: tests/test_minis_with_parent.py (16) + five existing tests re-pointed. Gates: pytest 6282, ruff, bp 0.
Hand-test: docs/PLANS.md Part J (seven checks), unrun. Open question put to the user: should a solved mini's tab sink
below the unsolved ones in a tabs hunt, as it does in a files hunt? (left where it is for now)
Staging also carries other sessions' commits (overlay, rollup, evidence) up to 35855fed, already pushed.

## Flicker fix — DONE 2026-12-18, branch `given-answers-flicker` (stacked on `given-answers-e2e`), two commits, see `git log -2`
api.ts exports `givenWritesInFlight(uid)`; HuntBoard's board-event handler skips its hunt refetch while it is true; the last
write to settle refetches (hunt-wide). ALL six given writes are counted (user 2026-12-18: "roll into the flicker fix"):
add / edit / remove / placement / feeds-nothing per puzzle with the last-in-flight rule; set-expected under its own key.
Gates: npm test 1099, build, tsc -p e2e, e2e 58 (tests M and M2); seven mutations went red. The first commit was
independently reviewed (no blocker); the second (add / edit / remove) was NOT separately reviewed.
KNOWN, accepted so far: a request that hangs (apiSend has no timeout) holds off that tab's board refreshes for the hunt.
## Shared browser-tooling rule — DONE 2026-12-18: ~/.config/agent-instructions 1a0987b, pushed; in shared/testing.md.
Both items under "APPROVED NEXT WORK" below are finished. What remains is "Next steps (the user's)".

## APPROVED NEXT WORK (user, 2026-12-18, just before a /clear: "Let's clear, then make the flicker fix and yes we should
## have a shared rule that using browser tooling is encouraged when helpful")

1. THE FLICKER FIX — approved. Do it on a new branch stacked on `given-answers-e2e` (head 957e1d66), in this worktree.
   - Problem: with two given-answer placements in flight, the first reply's board push makes the page refetch the hunt, and
     the SECOND answer's optimistic placement disappears until its own reply. Settles correctly; nothing is lost.
   - Agreed shape (about 5 to 8 lines): frontend/src/api.ts exports a check for "given writes in flight for this hunt"
     (the placement hooks already keep an in-flight counter per (uid, puzzleId): see `placementOptions`, `flightStart` /
     `flightEnd`); frontend/src/pages/HuntBoard.tsx's activity-feed handler (near line 236, `useActivityFeed`) skips its
     `invalidateQueries(["hunt", uid])` while that count is above 0. The last mutation's `onSettled` already invalidates,
     so nothing is missed. Check: `useSetGivenExpected` and the stage 1 hooks (add / edit / remove) are OUTSIDE that
     counter today; decide whether they should count too (the reviewer suggested routing set-expected through it).
     A teammate's change arriving while you have a write in flight is then shown when your write settles: fine.
   - It is shared refresh code: keep the skip strictly to "this hunt has given writes in flight in THIS tab"; the other
     invalidations in that handler (evidence, canvases, puzzle-images) are untouched.
   - Tests: frontend/e2e/given-live.e2e.ts test M currently asserts the transient with a `// OBSERVED:` comment — change
     it to assert the second answer STAYS placed after the first reply and its echo, and remove the comment; add a unit
     test in frontend/src/api.test.ts for the exported check and the counter returning to zero; prove by mutation.
     Gates: `npm run e2e` (57 tests, ~40 s), `npm test` (1093), `npm run build`, `npx tsc -p e2e`. Then an independent
     review, and update AGENTS.md's line that records the transient as "not yet decided", and the stage 4 hand-test
     note in docs/PLANS.md if it mentions the flicker.
   - Tell the user afterwards whether it also reduced the board-push load for the tapping tab (it should: fewer refetches).

2. A SHARED AGENT-INSTRUCTIONS RULE — approved: "using browser tooling is encouraged when helpful".
   - Source of truth is ~/.config/agent-instructions/ (a git repo), NOT ~/.claude/CLAUDE.md (generated). Edit a
     `shared/*.md` fragment (read `shared/testing.md` first: the natural home is beside "Where a layer has no test runner,
     say so plainly" and "Hand-testing: a script, not a list"), then `~/.config/agent-instructions/build.sh all`, verify
     the text appears in ~/.claude/CLAUDE.md, commit the source there, and PUSH that repo (other hosts pull it).
     If build.sh syncs `docs/agents/*.md` copies into projects, commit those in the affected projects too.
   - Draft the wording and SHOW IT TO THE USER before committing (it is their global rule). Points to carry: where a UI's
     behaviour is not reachable by the unit suite (clicks, focus, Escape, overlays, layout at phone width), reach for
     real-browser tooling rather than leaving it to inspection or a hand-test; adding it as a dev-only dependency is
     fine without asking; pin to a browser already on the machine where possible; never fixed sleeps or retries; a fake
     backend must behave like the real one (including pushes/echoes), or the tests prove less than they appear to; say
     what still needs a person (a real server, a real device). The evidence: on puzzbot the first browser run found two
     real bugs that every other gate had passed.
   - This session's project memory already holds the puzzbot-only version: `dev-tooling-dependencies-ok`.

## What automation did NOT cover
- Stage 3's sheet tab has never run against a real spreadsheet (Google Sheets is faked in tests).
- Stage 4's dialog is now clicked by the browser tests (see above), against a fake API; never on the real server or a real phone.
- Nothing has run on a real Discord server. CI (MySQL 8.0, the project's own Python) has not run; the stage gates ran
  on Python 3.13 (first the subpuzzle-stage-3 venv's; `pipenv run` works in this worktree since 2026-12-18).
The four hand-test scripts are in docs/PLANS.md ("Given answers, stage N: to check on test"), written from the code, unrun.

## Final decisions (beyond the spec)
- Given answers = puzzle_answers rows with given = 1, loaded into PuzzleData.given_answers, never `answers`.
- A mini's hidden group is type `Minimeta`, memberless, made by `_hidden_group_for`, dropped at every mini-row delete.
- Placing holds the parent's and all its minis' locks; a given placement adds no tag and announces nothing.
- The matching tab is an additional_sheets row (given_matching = 1) titled "Matching (<puzzle>)", Tables named from the page id;
  `MatchingLayout` shares `ensure_matching_tab` with the hunt tab; the refresh is background, debounced per puzzle, and
  takes the puzzle's lock inside its rollup lock while making the tab (bot/core/locks.py): never await it under that lock.
- The dashboard dialog is two tables worked by tap-then-tap (no drag, no chips); decisions in frontend/src/lib/givenMatching.ts.

## Open questions for the user
- Board-push load: each placement pushes the board and every open tab refetches it; nothing coalesces. Filling a mini fast
  with 4+ dashboards open can load the server (the 2026-12-04 saturation). Cheapest fix: coalesce board publishes per hunt
  for a few hundred ms, or debounce the client's handler. Decide before MIT.
- Collapse doubled spaces inside a given answer? (kept today; such an answer cannot be matched by typed words in Discord)
- `!feeds Oxtail ARIELL` (typo) falls to the group path and complains about the group "Oxtail": want a given-specific reply?
- Tab title "Matching (<puzzle>)" vs "<puzzle> matching"; the tab drops the hunt tab's Unsolved / Puzzle / Target of columns.
- The 200-per-paste cap; `!edit_given A = B` syntax; three reply lines invented in stage 2; "Remove" with no confirm.
- The guide's generated screenshots do not yet include the dialog or the given-answers section (owed).

## Next steps (the user's)
1. Merge: fast-forward local staging to the stage 4 head (or stage by stage).
2. Before the push: pre-flights for migrations 081 and 082 on test (their headers). A push to staging deploys to the test site.
3. Hand-tests on test, in order: stage 1, 2, 3 (needs a real spreadsheet; tabs hunt and files hunt), 4. Then check-2a.sh post.
4. Then live (main), with the same pre-flights. Once given answers exist on a site: fix forward only, never roll back.
5. After merge: archive .ai/active and the plans; remove this worktree (harvest .superpowers/sdd ledgers first if wanted).

## Environment notes
`pipenv run` works here (since 2026-12-18). `frontend/node_modules` is a real install.
Ledgers (rulings, deferred minors): .superpowers/sdd/<plan>/progress.md (gitignored). Mock-up screenshots: .superpowers/sdd/*/mockup/.
