# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot
Started: 2026-12-25
Status: in progress — docs(hand-tests): the 26 December run is complete @ 3a567bfd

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
- `bridge-cse_01AJEeokJmYz5Wcmy6S5R6sB` (compact-header, 0 ahead of main) — last commit 2026-12-25 12:22: docs(guide): the Arrange and Matching pictures, with "2 groups" as it is now written
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `sheet-engine` (0 ahead of main) — last commit 2026-12-25 10:48: fix(sheets): close the gaps left after stages 4 to 6
<!-- /worktree-census -->

## Goal

Session began as the hand test of the sheet engine, mode choice and board design. That is
FINISHED (record: docs/hand-tests/2026-12-25-combined-run.md, header has the full result).
Now: three small features the user asked for on 2026-12-26, and shipping to live.

## Current status

- Staging 08eb9842, pushed, CI green as of 76ec15bd (later pushes are docs + release files).
  102 commits ahead of main; migrations 086 to 092 have never run on live.
- Extension 1.8.0: Chrome store live; Firefox xpi signed and published on staging. Firefox
  auto-update and the dashboard update notice read the LIVE site, so they wait for the ship.
- Guide is current (text + the one changed picture). Pictures: PW_PATH set, CHROME_PATH UNSET.
- User confirmed `!start_reminders` works (2026-12-26).
- Tick-list page for the hand test: https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z

## Final decisions (this session)

- Extension follows a tab out of a shared spreadsheet with a ten-second "left address" window;
  server pushes sheet_moved first. Copy-then-delete order NOT changed (user chose option 1).
- Unknown bang commands stay silent (user: "best not to").
- D25: only the welcome link was wanted, NOT empty groups on the board.
- Shell Game full-size test judged unnecessary; cut-down check passed.

## Outcome (2026-12-26): FINISHED

- LIVE: main a11826ef (tree == staging dc958253), migrations to 093, post-checks clean
  (user confirmed). Carries the sheet engine, three modes, board design, reminders, Puzzle
  Chat 1.8.0, and the last pre-MIT batch: backsolve + varied solve lines + solve toast,
  reconcile one half at a time, renamed tables healed, emoji for team servers + button,
  dark-mode fixes, the guide for all of it.
- Both hand tests complete, all passed: docs/hand-tests/2026-12-25-combined-run.md and
  docs/hand-tests/2026-12-26-reconcile-tables-backsolve.md.
- User, 2026-12-26: feature freeze until MIT is over. Fixes only.
- Dependabot: 0 open (four dismissed 2026-12-26).

## Left over, none of it blocking

- Local staging is a docs commit or two ahead of origin (hand-test record, this archive).
  A push restarts the test bot; let it ride with the next real push.
- Merged agent worktrees and branches still exist: agent-a12412a02baae7ca0 (split-reconcile),
  agent-ad4f931ef4f83db51 (table-rename-heal), agent-ad11e8a02fdd3d0e3 (backsolve),
  agent-a8b3637527b5475d0 (emoji-copy), agent-ac5dbfb709296b1b2 (copy-emoji-button). All
  merged into staging; remove them when the user says so.
- Offered and unanswered: make the All puzzles table's Actions column stick to the right
  at half-screen width. After MIT.
- On live, by hand: `!copy_emoji` on existing team servers; `solve_lines_by_user` in
  live's config.json if wanted.

## Lessons (also in memory)

- Agent-tool worktrees start from an old commit: first line of every delegated brief is
  `git checkout -b <name> staging`.
- Run the extension's vitest after any merge that adds text to bot/.
- Guide pictures: PW_PATH set, CHROME_PATH unset.

## Open questions

None blocking.
