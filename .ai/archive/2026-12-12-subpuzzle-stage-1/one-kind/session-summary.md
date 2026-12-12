# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/one-kind
Started: 2026-12-11
Status: in progress — docs(plans): point 5 commit ids after the rebase; pushed to staging @ da5b7e34

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `puzzbot` (staging, 47 ahead of main) — last commit 2026-12-11 20:49: docs(plans): point 5 built; its checklist for the test site
- `bridge-cse_01AJEeoi9piszC6RACrXj71i` (worktree-bridge-cse_01AJEeoi9piszC6RACrXj71i, 1 ahead of main) — last commit 2026-12-11 14:06: fix(dashboard): empty evidence note shows a clickable "Add note…" placeholder
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
<!-- /worktree-census -->

## Goal

"One kind of puzzle": remove per-kind special cases. Authoritative spec is
docs/PLANS.md, "Puzzle kinds" → "Rulings (user, 2026-12-11)". Order agreed:
point 1 (1a–1g), then the child drawer (point 5), then the `subpuzzle` tag
(2–4, 6). All before MIT Mystery Hunt, January 2027.

## Current status (2026-12-11, end of second session)

- **Point 1 (1a-1g) and point 5 are built, merged to staging and PUSHED** (origin/staging
  4b4953d5, deployed to the test site). Nothing has been hand-tested. Not on live.
- Key commits: 1g 644e96a6; point 5 server c88af68f, dashboard + guide 77eb0a40.
- Last full run (on the rebased branch): pytest 5420, vitest 832, tsc, ruff, basedpyright clean.
- Branch `one-kind-matching` = staging + ONE unpushed docs commit (corrects commit ids in
  docs/PLANS.md). It rides with the next push; do not push it alone (a push restarts the bot).
- The push also carried another session's staging commit 56eda864 (evidence "Add note…"
  placeholder, EvidencePanel.tsx only); the user was told.
- Rulings this session (all in docs/PLANS.md "Puzzle kinds"): `parent_puzzle_id` is dropped;
  a target puzzle with both subpuzzle and feeds members reads "meta"; point 5 row/drawer
  rulings; a child's thread as a chat in the extension goes with the subpuzzle work.
- Global instructions gained "Hand-testing: a script, not a list" (agent-instructions 1614c5b).

## Next steps

1. USER: run the hand-test scripts on the test site, both in docs/PLANS.md: "Point 1: to
   check on test" (20 checks, do 16-20 first) and "Point 5: to check on test" (12 checks).
2. Open for the user: target puzzles solved before 1g stay on the live spreadsheet (no
   backfill built; not yet asked for).
3. Then the `subpuzzle` tag design pass (points 2-4, 6). Open: migration for existing hunts;
   why hunt 187 has children solved with 2-7 answers while expected reads "1?"; a child's
   thread in the extension. Use brainstorming -> spec before code. Due before MIT Mystery
   Hunt, January 2027.
4. Ship to live only after the user's testing (agents cannot push main).
5. Leftovers safe to delete: `.ai/active/mockup-*.patch`, `.ai/active/shoot-probe-child-drawer.mjs`.
   Mock-up servers on :8741 and :8737 were stopped.

## Notes

- Tests run from this worktree with the main checkout's venv:
  `PIPENV_PIPFILE=/home/russ/projects/puzzbot/Pipfile pipenv run python -m pytest`.
  config.json and google_secrets.json were copied in (gitignored).
- frontend/node_modules is a symlink to the main checkout's.
- Mock-up page served from scratchpad on port 8737 (`pkill -f "http.server 8737"`).
- Talk to the user in structural terms: target puzzle, group, tag.
