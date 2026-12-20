# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/bridge-cse_01AJEeohqn2GJuSZpC6RWfHn
Started: 2026-12-19
Status: ready for handoff — staging pushed @ 1336813c (flaky given-answers test fixed); all test checks passed; NOT live

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `puzzbot` (staging, 84 ahead of main) — last commit 2026-12-20 00:34: test(answers): normalise ids as whole numbers, longest first
- `given-answers-1` (minis-with-parent, 81 ahead of main) — last commit 2026-12-19 21:50: fix(overlay): save oversize jigsaws as a sharp JPEG before reducing sharpness
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `subpuzzle-stage-3` (name-lists, 0 ahead of main) — last commit 2026-12-14 13:56: archive: wrap session — subpuzzle stage 3 and name lists
<!-- /worktree-census -->

## Closing note (added 2026-12-20 when this was archived by another session, at the user's request)
The work is finished and LIVE: it went out in main 70eaff14 (tree == staging 1b1bba3c) with the given-answers
work. The live pre-flight for migration 084 that "Next steps" below still lists as owed was run that day: 0 rows,
and the post-check was clean (264 evidence items, none marked used). Nothing below is pending.

## Goal
Evidence for jigsaws: attached evidence in strip/overlay, overlay Fit over all pieces, "used" evidence (migration 084) hidden in the Evidence view, roll-up Image column (only once a roll-up has an image).

## Current status
- Spec: docs/superpowers/specs/2026-12-19-evidence-jigsaw-design.md (authoritative; amended by user decisions today)
- Plan: docs/superpowers/plans/2026-12-19-evidence-jigsaw.md (Tasks 1-7)
- SDD ledger (rulings, deferred minors): .superpowers/sdd/2026-12-19-evidence-jigsaw/progress.md
- Branch worktree-bridge-cse_01AJEeohqn2GJuSZpC6RWfHn, based on local staging 3f3a6944. NOT pushed, NOT merged.

## Final decisions (user)
- Attached evidence shows in strip AND overlay picker; used evidence hides only in the Evidence view.
- Used = marked, else target solved; manual overrides either way.
- Roll-up Image column: upgrade existing in place (option B) via a column insert from the Table's header row to the sheet bottom (bot header rows untouched); band width follows the Table; column only once the roll-up has an image to show; never removed.

## Rejected approaches
- insertRange over Table rows only (tears solver grid); whole sheet column insert (shifts bot header at fixed cells); Image column on every roll-up.

## Next steps
1. DONE: final review + fix wave + re-review clean.
2. Pre-flight 084: TEST done (0 rows, 2026-12-19); LIVE still owed before main.
3. DONE: merged to staging + pushed e14f20ea. NEXT: run docs/hand-tests/2026-12-19-rollup-image-column.md.

## Open questions
- Live Sheets behaviour of partial insertRange through a native Table (hand-test checks 1-2).

## Overlay save fix (2026-12-19, pushed 35855fed)
- Root cause: 64 MB PNG jigsaw > 25 MiB cap; Hypercorn answers 413 early and closes, Plesk nginx (buffers body) logs 502, so the 413→1× fallback never ran.
- 5719d193: /api/auth/me returns upload_max_bytes; uploadSharpest checks size before uploading.
- 35855fed: ladder PNG@sharp → JPEG q0.92@sharp → up to 3 smaller JPEG scales → "Too large" error; nothing over the cap is sent.
- Upload cap = config.json web.attachment_max_bytes (per server; restart bot). Cloudflare free caps uploads at 100 MB.

## Test results (user, 2026-12-19/20)
- Note-only evidence keeps 4 cols; first image adds Image column; attached evidence appears in overlay; image strip OK.
- Solver work moves fine when the Image column is inserted (full-layout check passed on real Sheets).
- Overlay save works after page reload (new bundle); root cause 413→Apache "Broken pipe"→502 confirmed in Plesk logs.
- Live pre-flight 084: 0 rows.
- Saved jigsaw zoomed in: fully legible (user, 2026-12-20).
- Compact-tab checks passed (user). Guide text pushed c47be273. Mark-up Ctrl+wheel zoom fix e2ac2769 (anchor ignored the centred margin box offset).
