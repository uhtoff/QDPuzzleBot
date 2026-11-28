# Current Spec

## Goal
Land PR #4 (Lexi, Google account linking + Drive sharing) on local `staging` with all known
review fixes, then close the PR with a thank-you (no push to her fork).

## In scope (branch `google-linking`, this worktree)
Done: rebase onto staging (ccbcbc5, clean); migration 066 -> 069 (69779c5); plan carried (abf2837).
Fixes (numbering = review findings from 2026-11-27 chat review; X1 = external review
docs/reviews/2026-11-27-48-hour-commit-review.md "Pending 1"):
- X1 revoke order: keep the share record until Drive revoke succeeds (or 404).
- F1 set_hunt_role gating an open hunt must revoke shares from linked users without the role.
- F2 _ensure_file_shared: re-check link (same email) + hunt access under the per-file lock.
- F4 team_servers hooks must not await Drive work inline before kicks/invites (schedule).
- F5 set_sheet_mode: forget_file only when delete_file succeeded.
- F6 _spawn runs tasks in a fresh contextvars.Context (no retry notices to command channel).
- F7 share removed in Drive never restored: bounded by memo TTL (no Drive re-check) — note only.
- F8 google_auth handlers: no sync DB calls on the event loop.
- F9 + memo plan: .ai/plans/2026-11-27-drive-share-check-memo.md (in-process memo + cooldown
  check before scheduling).
- F10 invalid OAuth state -> redirect with google_link=error, not JSON 400.

## Out of scope
Polling interval; folder-wide writer scope (user accepted); push; applying 069 to any DB.

## Constraints
- Keep Lexi's commit + authorship; fixes as separate commits, one logical fix each.
- Tests: /home/russ/projects/puzzbot/.venv/bin/python -m pytest ... (worktree has no pipenv venv).
- test_google_link_store needs 069 applied to puzzlebot_test (not done; CI applies it).
- basedpyright bot/ before merge; ruff; frontend tests if touched.
