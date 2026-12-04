# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/bridge-cse_01AJEeojBTEHJFUbV1RdQmeN
Started: 2026-12-03
Status: ready for handoff — task finished and archived; local staging e47f033c is 4 commits ahead of origin/staging 0d9aeb70 (unpushed), main untouched

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `puzzbot` (staging, 15 ahead of main) — last commit 2026-12-03 15:59: fix(dashboard): on a phone a puzzle's name gets its own line
- `bridge-cse_01AJEeoiXBMzftxvxmodmB4d` (minimeta-matching, 2 ahead of main) — last commit 2026-11-29 23:09: docs(answers): given-feeder duplicates ask rather than block
- `multiple-answers-3` (1 ahead of main) — last commit 2026-11-29 18:52: archive: wrap session — multiple answers stage 4 build
- `compact-header` (board-tidy, 0 ahead of main) — last commit 2026-11-12 22:12: feat(manage): Manage view becomes one column of matching sections; danger zone last
- `image-overlay` (0 ahead of main) — last commit 2026-11-28 18:52: docs(archive): image tools, extension 1.2.2 tab reuse and image overlay task notes
- `image-tools` (0 ahead of main) — last commit 2026-11-27 15:02: fix(dashboard): one notice for a link to a deleted puzzle
- `matrix-spike` (3 ahead of main) — last commit 2026-07-31 17:59: docs(spike): park the matrix spike with an honest resume note
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `voice` (0 ahead of main) — last commit 2026-11-08 13:08: fix(voice): voice cleanup turns per-puzzle voice off; !update_settings refuses every field the generic commit skips
- `working-3` (0 ahead of main) — last commit 2026-11-08 10:14: feat: remind at hunt creation when the server gates the organiser tier
<!-- /worktree-census -->

## Goal
Revise docs/user-guide.md up to Puzzle Chat 1.5.0 and every change since the last catch-up (2026-11-29),
reorganised so the dashboard and the extension lead and Discord is the secondary route (chat and voice
aside). User also asked for fake screenshots of the dashboard with an invented hunt.

## Current status
- docs/user-guide.md fully rewritten: 15 pages (Overview, Getting started, The hunt board, Working on a
  puzzle, Solving, Puzzle Chat, Metas and groups, Minimetas, Evidence, Images, Google Sheets, Discord,
  Organisers, Admins, Quick answers). Headings are no longer numbered.
- frontend/build-guide.mjs: RENAMED_IDS rewritten (every old id -> current heading, no chains) and new
  RENAMED_PAGES stubs so old /guide/<page>.html addresses forward.
- docs/commands.md: "Admin settings" -> Manage (4 rows), voice cog listed, organiser role names, three
  commands added to the permissions table.
- Screenshots: ops/guide-screenshots/ (dashboard: real SPA build + mocked API in Playwright) and
  ops/guide-screenshots/extension/ (real panel/options with a fake chrome global). Invented hunt
  "Midnight Carnival Hunt". Old .jpg screenshots removed.
- Fact-check findings applied; screenshots final. Committed on guide-revision: 03b62550 (guide + pictures +
  build forwarding), 41581289 (screenshot scripts), 574fd1b2 (commands.md). NOT merged to staging, not pushed.
- A preview of the built guide may be running: python3 -m http.server 8747 (stop with pkill -f 'http.server 8747').

## Final decisions
- Dashboard way first everywhere; Discord commands as a short "From Discord:" line per task and collected on
  the Discord page; docs/commands.md stays the full reference.
- Admin-only "View as" and the root-only Load page stay out of the guide (user decision 2026-11-29).
- Multi-meta unplaced answers stay documented, Matching first.
- Narrow images (panel, phone, dialogs) use <img width=…> so 2x screenshots do not render oversized.

## Rejected approaches
- A Vite dev server for screenshots (writes its cache into the main checkout's node_modules through the
  symlink); a scratch `vite build` served by Playwright request interception is used instead.

## Next steps
1. (done) fact-check findings applied, screenshots reviewed.
2. (done) Build check: `cd frontend && node build-guide.mjs`, `npx vitest run guide-lib.test.mjs`; in-guide
   anchors resolve (script in the session scratchpad; trivial to rewrite).
3. (done) symlink removed, committed. Remaining: the user reviews, then ff-merge guide-revision into staging
   and push (a push to staging deploys, so ask first).

## Open questions
- See the list handed to the user at the end of the session (UI strings that disagree with behaviour).

## Outcome (2026-12-03)
staging == origin/staging == 0d9aeb70: guide rewrite, generated screenshots, commands.md fixes, "How a hunt goes" +
plain-Group advice, New group dialog defaults to Group (27989154). The push also carried four commits other
sessions had left unpushed on local staging (ac3b654c, e3cd42d0, a12a83e4, e9a6f62e). Live (main) not updated.
Open for the user: the product oddities listed in the session's final report (Arrange hint wording, "Admin
settings" in the New hunt form, phone header menu, controls shown to non-organisers, reminder tips, sheets-mode
button).

## Follow-up (2026-12-03, later)
Branch dashboard-oddities, ff-merged into local staging, not pushed (the user asked for the merge only):
00812c68 Arrange hint + New hunt form wording; 17990c9d organiser-only controls hidden from solvers and the
sheets-mode button follows the server's rule; b7b6f8b1 phone header menu (User guide, Privacy); e47f033c phone
rows stack below 600px (hooks/useStackedRows.ts), mini-puzzle answers drop under the name. Phone layouts were
measured in headless Chromium, no unit test. Still open: the !start_reminders tips, before MIT (see memory).

## State at close (2026-12-03)
- origin/staging 0d9aeb70 is deployed on the test site (guide regroup etc., CI green). Local staging e47f033c adds the
  four dashboard-oddities commits; the user asked for the merge only, so they are NOT pushed (a push deploys).
- main (live) is 99483bce: none of this session's work is live.
- Nothing is running: the LAN preview server on 8747 is stopped, all sub-agents finished.

## Noticed and not raised with the user (not fixed)
- The bin on a puzzle's extra sheet (drawer) and on a hunt working sheet deletes the Google tab on one click, with no
  confirmation (frontend/src/components/PuzzleDrawer.tsx, HuntInfoPanel.tsx). Now organiser-only, still unconfirmed.
- docs/commands.md says `!setup_server` is for "server owner + hub admin"; the code accepts the server's owner or an
  admin there (bot/core/server_setup.py ~311). Left alone: the wording may be deliberate.
- The New group dialog's help text says "Creates a new category with a channel and Google sheet" for every type,
  including a plain Group; not checked whether a plain Group gets a sheet.

## Still open for the user
- Push local staging (4 commits) when wanted; ship staging to main when ready.
- !start_reminders tips need revising before MIT (memory: reminders-before-mit).
- A look at the phone layout on a real phone once it is on the test site (it was verified in headless Chromium only).
