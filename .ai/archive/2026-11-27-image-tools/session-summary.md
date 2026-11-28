# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/image-tools
Started: 2026-11-27
Status: archived 2026-11-28 — margin + image links live (ff3eb59); overlay shipped separately (see 2026-11-28-image-overlay)

## Goal
Three image features on branch `image-tools`, built in order:
1. Mark-up margin — DONE, on staging + pushed (test site).
2. Image links in Discord — DONE, on staging + pushed (test site) @ 3fcea8a.
3. Image overlay tool — NOT STARTED. Plan: docs/superpowers/plans/2026-11-27-image-overlay.md (9 tasks), spec docs/superpowers/specs/2026-11-27-image-overlay-design.md. Agreed execution: subagent-driven (superpowers:subagent-driven-development).

Specs in docs/superpowers/specs/2026-11-27-*.md are authoritative.

## Current status
- `image-tools` was rebased onto staging (7a09d77, extension-only commits) and staging fast-forwarded to it; `git push origin staging` done 2026-11-27 → deploys to the test site (puzzbot.com).
- Checks at push: pytest 3718 passed, basedpyright 0 errors, ruff clean, vitest 303 passed, npm run build OK.
- Not on main/live.

## Final decisions (user)
- Overlay: mouse/keyboard only; flatten-only save; export grows to fit visible layers; 25% working frame; mark-up not carried into overlay (picker warns); Alt+click eye solos a layer.
- Evidence shows in its source puzzle's strip; nothing goes strip→evidence.
- Arrows on overlays are drawn afterwards in the mark-up editor.

## Open items
- Residual (offered to user, not yet answered): POST /api/media/<id>/post doesn't check `attach_files` or a locked thread (`manage_threads`) — the relay webhook bypasses Discord's own checks. Small fix in `_member_channel_gate` (bot/web/api.py).
- User manual testing on the test site: see open-questions.md.
- Full rulings + deferred minors: .superpowers/sdd/2026-11-27-image-links-in-discord/progress.md (gitignored scratch, this worktree only).

## Next steps
1. Hear back on manual tests / the residual permission fix.
2. Start the overlay plan subagent-driven from this worktree (create a fresh branch from current staging if image-tools is merged/stale).
3. Before overlay: merge-check against the `multiple-answers` branch (it also edits bot/cogs/puzzles.py and bot/web/actions.py heavily).

## Environment notes
- No pipenv venv in this worktree: `/home/russ/projects/puzzbot/.venv/bin/python -m pytest tests/ -q` from the worktree root.
- frontend/node_modules is a symlink to the main checkout's.
- basedpyright: `/home/russ/projects/puzzbot/.venv/bin/basedpyright --pythonpath /home/russ/projects/puzzbot/.venv/bin/python bot/`
