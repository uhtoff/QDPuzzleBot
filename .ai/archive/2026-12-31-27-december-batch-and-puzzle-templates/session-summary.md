# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot
Started: 2026-12-26
Status: paused — Hand tests: puzzle templates all passed; how Rows Garden fills a row @ cdb295b6

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `agent-a12412a02baae7ca0` (split-reconcile, 0 ahead of main) — last commit 2026-12-26 09:01: feat(reconcile): run only the Discord half or only the Sheets half
- `agent-a8b3637527b5475d0` (emoji-copy, 0 ahead of main) — last commit 2026-12-26 09:12: docs: team servers' emoji (commands, playbook, AGENTS)
- `agent-ac5dbfb709296b1b2` (copy-emoji-button, 0 ahead of main) — last commit 2026-12-26 10:17: feat(dashboard): Copy emoji from the hub, the dashboard's !copy_emoji
- `agent-ad11e8a02fdd3d0e3` (backsolve, 0 ahead of main) — last commit 2026-12-26 09:07: feat(dashboard): a Backsolved tick in the solve window
- `agent-ad4f931ef4f83db51` (table-rename-heal, 0 ahead of main) — last commit 2026-12-26 08:55: test(sheets): a moved tab's Table is named for its new page, whatever it was called before
- `board-grow` (0 ahead of main) — last commit 2026-12-23 13:43: feat(markup): a selection takes lines, text and stamps as well as pieces
- `bridge-cse_01AJEeoiP1ExEqQfsbAMqBKh` (ship-reference-links, 2 ahead of main) — last commit 2026-12-31 14:45: Board header: Reference sheet by name, and a link to the Meta Matching tab
- `bridge-cse_01AJEeokJmYz5Wcmy6S5R6sB` (compact-header, 0 ahead of main) — last commit 2026-12-25 12:22: docs(guide): the Arrange and Matching pictures, with "2 groups" as it is now written
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `sheet-engine` (0 ahead of main) — last commit 2026-12-25 10:48: fix(sheets): close the gaps left after stages 4 to 6
<!-- /worktree-census -->

## Current status

**Live**: main 5b9035c8 (tree == staging 1b836e20, migrations to 094).

**On staging and pushed to test (a7ebe8eb), NOT live, no migration, next free 095:**
- 95fac574 docs; dd4f8719 Matching Show starts on Non-target puzzles
- 28b51277 register-sheet (`!register_sheet`, Manage -> Unregistered tabs)
- d819091d Helping page renamed Hunt admin, buttons lined up
- c6c84301 Hunt admin at `/admin/hunts` for admins on a hunt's server or its hub (root sees all)
- a7ebe8eb finished categories go last in their own hunt's block (`bot/core/category_order.py`)

Specs: docs/superpowers/specs/2026-12-27-{register-sheet,hunt-admin-access,finished-categories-last}-design.md.
CI on a7ebe8eb: see `gh run view 52155011155`; checked after the push.

**Local on staging, NOT pushed:** hunts and voice categories keep to their own hunt's block (found in FC11; new hunt below
all hunts, voice at the end of its own, `!reconcile` reports `voice_category_order`). FC1 to FC11 passed; FC12 to FC17
re-check this and need it on test. The user must agree to the push (it restarts the test bot mid hand test).

## Update 2026-12-27 late

- All hand tests pass (FC, RS1-25, HA, SM). staging e17dd416 on test, CI green.
- LIVE: the user pushed main = d50fdd61. Nothing pending.
- CL1 done (user): the test hunts and roles are gone.

## Next steps

1. The user runs the hand tests from the tick-list page https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z
   (run id `2026-12-27b`; ids were renumbered 2026-12-27 evening, setup is now copy-paste). Read results with
   db_list on `runs/2026-12-27b/results`, slug 85b5bfdf-f036-4e5a-9080-972dd708d058; a check with no document is
   not done. Record results in docs/hand-tests/2026-12-27-second-batch.md; fix what fails. See the `hand-test` skill.
2. Then build the ship commit for the user to push `main` (agents can't; recipe in memory
   live-deploy-held-2026-11.md). No migration, no pre-flight.
3. The user shares the three team decks before the meeting; their screenshots may show the old tab order
   and Show choices.

## Notes

- Fixes-only freeze before MIT, except what the user asks for.
- Hunt order is kept in blocks per hunt (user, 2026-12-27), never at the bottom of the server.
- `.ai/active` holds nothing else. The local docs commits (second-batch.md, hand-test page) are unpushed on purpose: a push
  restarts the test bot. Let it ride with the next push.
- Decks: solver https://claude.ai/artifact/AfBdWjh17fDLFs18SBydzw
  organisers https://claude.ai/artifact/5nnQaq751w8yxi6PA8vpD3
  admins https://claude.ai/artifact/3E7a1qtgpehftLcXk8fKUQ
- Spotted, not fixed: user guide says the Sheets mode can be switched only on an empty hunt; it can
  be changed at any time.

## Closed 2026-12-31

- Live: main a54cd203 (matching pin/sort, extension dev-dependency fixes), pushed by the user; CI passed.
- On staging and test only: puzzle templates (b2007cb0). All 11 hand tests passed; waiting for the author's agreement.
- Ship commit for the templates: as usual from staging, plus `template_spreadsheet` in the live config.json.
