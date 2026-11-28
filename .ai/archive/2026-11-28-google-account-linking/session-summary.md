# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/bridge-cse_01AJEeohhMGJzbFiYzMgPP2p
Started: 2026-11-27
Status: DONE — PR #4 landed, on origin staging + main (01f3cca); PR closed 2026-11-28

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `puzzbot` (staging, 0 ahead of main) — last commit 2026-11-28 21:06: docs(guide): overlay button names as shown
- `bridge-cse_01AJEeoiXBMzftxvxmodmB4d` (multiple-answers, 31 ahead of main) — last commit 2026-11-26 21:20: feat(answers): join with ' / ' when an answer holds a '/'
- `compact-header` (board-tidy, 0 ahead of main) — last commit 2026-11-12 22:12: feat(manage): Manage view becomes one column of matching sections; danger zone last
- `image-overlay` (0 ahead of main) — last commit 2026-11-28 18:52: docs(archive): image tools, extension 1.2.2 tab reuse and image overlay task notes
- `image-tools` (0 ahead of main) — last commit 2026-11-27 15:02: fix(dashboard): one notice for a link to a deleted puzzle
- `matrix-spike` (3 ahead of main) — last commit 2026-07-31 17:59: docs(spike): park the matrix spike with an honest resume note
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `voice` (0 ahead of main) — last commit 2026-11-08 13:08: fix(voice): voice cleanup turns per-puzzle voice off; !update_settings refuses every field the generic commit skips
- `working-3` (0 ahead of main) — last commit 2026-11-08 10:14: feat: remind at hunt creation when the server gates the organiser tier
<!-- /worktree-census -->

## Goal
Land Lexi's PR #4 (Google account linking + Drive sharing) with all review fixes.

## Outcome
- Rebased onto staging; migration renumbered 066 -> 069; Lexi's commit ccbcbc5 kept intact.
- Fix commits f158c27..0dc979e (revoke order, failed-delete records, fresh context, non-blocking
  member hooks, post-share access re-check, gating sync, OAuth state redirect, async web pool,
  per-poll share-check memo); guide note 01f3cca. A parallel session added 457912b, 9b1eb09,
  051e2a9 from docs/reviews/2026-11-28-staging-review.md.
- 069 applied to local puzzlebot_test via migrate.py; leftover sentinel rows from early failing
  store-test runs deleted.
- Tested on puzzbot.com by the user: link -> share (name shows, no email) -> unlink revokes;
  link-only access intact. Role-loss test skipped by choice. PR #4 closed; all on staging + main.

## Findings worth keeping
- Google sends a one-off "You shared some Google Account data with <site>" email on first link;
  Drive shows "Due to a change in a parent folder, an item was shared". Neither suppressible.
- Hunt folders created before 47436b2 (2026-11-01 15:58 UTC) have no anyone-with-link share
  (e.g. test's Singletons folder; user will delete it).
- Read-only Drive checks: PYTHONPATH=. .venv/bin/python with bot.utils.gsheets.get_drive().

## Remaining (user-owned)
- Live: separate OAuth client for https://<live dashboard host>/api/auth/google/callback (same
  host as live's Discord oauth_redirect_uri), three web.google_oauth_* keys in live config.json,
  restart. Review doc suggests holding live config until satisfied.
- Known unfixed: a share removed by hand in Drive is never restored.
