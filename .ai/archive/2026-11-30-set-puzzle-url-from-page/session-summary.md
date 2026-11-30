# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot
Started: 2026-11-30
Status: paused — fix(teams): a shared link only fills blank or guessed links — a team's change never replaces another team's link @ 815c96b3

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `bridge-cse_01AJEeohzzfk6ShDAd552sWU` (load-monitoring, 0 ahead of main) — last commit 2026-11-30 16:20: refactor(metrics): make category_count public (used by the load API)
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

## State at handoff (2026-11-30)

- Live == main 2739f30e (migration 072 latest; next free migration 073).
- Shipped 2026-11-30 14:42: main 2739f30e ("Ship staging to live: Puzzle Chat 1.3.0 is the newest release…")
  == staging 52fd6c9f, pushed. versions.json latest 1.3.0 is live, so older copies get the update notice.
- Extension source is 1.3.1 (manifest), unreleased: X1/X2 fold fixes + a616ef36 registry-binding fix,
  verified by Russ on Chrome. Test zips in `extension/dist/`.
- Previous task archived: `.ai/archive/2026-11-30-staging-review-remediation/`.

## Next task (Russ wants it before the next store upload)

"Set a puzzle's URL from its page" — roadmap row in `docs/PLANS.md` ("Extension: set a puzzle's URL
from its page"; it holds every decision so far). Phase 1 only:
- right-click (`contextMenus`, contexts page + link) + toolbar action + keyboard shortcut, all granting
  `activeTab`; "This is the page for…" lists the hunt's puzzles; picking one sets its URL via the existing
  set-URL route.
- ordering: puzzles whose URL still equals the create-time guess (one shared function with create_puzzle)
  or is blank come first; then fuzzy match of tab title against names.
- which hunt: path-prefix of hunt URL dir → unique host (incl. hosts learned from puzzles' URLs; never
  shared hosts like Google Docs) → tab group / last-viewed → ask.
- Ship it as part of the next extension version (1.3.1 is unreleased; Russ decides whether that becomes 1.4.0).
- Phase 1b "Show chat for this page" and phase 2 (id/key matching, per-site grant) come later.
BUILT + PUSHED to staging/test 2026-11-30 (origin/staging 59866155; rebased onto the load-monitoring work).
Extension is 1.4.0 (manifest); Firefox now declares browsingActivity. Not on main/live. Russ hand-testing the
1.4.0 zips on fedora — checklist (a)-(h): toolbar with panel open → picker; right-click PDF link on PB showPuzzle →
PDF beside, chat on both; menu inside PDF viewers?; Alt+Shift+L on PDF; inline Replace confirm; Firefox toolbar
opens / X closes; two-team push + pull; Firefox restart keeps menu (needs signed build).
Release order: server must reach live BEFORE 1.4.0 goes to the stores. Chrome privacy form: tick "Web history".
Parked: Replace button unstyled/no focus; guide says "solved last" but solved only breaks title-score ties.
Worktree .claude/worktrees/set-url-from-page + branch still present (merged) — remove after hand tests.

## Open (low priority)

- Optional: separate DB user for test (`puzzbot_test` on `puzzbot_new_test`, MAX_USER_CONNECTIONS 60);
  SQL is in the archived session; Russ's call.
- Chrome extension menu inside the native PDF viewer: verify when building (probably absent).
