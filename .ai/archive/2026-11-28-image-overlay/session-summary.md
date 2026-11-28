# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot/.claude/worktrees/image-overlay
Started: 2026-11-27
Status: archived 2026-11-28 — user-tested OK on test; live via main 5c29020 (tree == staging 5610bdf), pushed by user

## Goal
Image overlay tool (third of the image-tools series): full-screen modal from a puzzle's image
strip to lay images over a background, move/scale/stretch/rotate/fade/blend/crop them, and
copy / save to puzzle / download the flattened PNG. Existing mark-up comes in as a flattened
snapshot ("Include mark-up" per image, default on; background grows for margin marks).

## Authoritative docs (on this branch)
- Spec: docs/superpowers/specs/2026-11-27-image-overlay-design.md (amended @ 8344169)
- Plan: docs/superpowers/plans/2026-11-27-image-overlay.md (Task 0 + Tasks 1–9)

## Current status — ON STAGING, PUSHED (test site) @ 52909de, 2026-11-28
Rebased onto staging 84b564b (conflicts: import lines only in markupSnapshot.ts, PuzzleImages.tsx) and ff-merged; pushed.
Executed subagent-driven: every task reviewed; fix rounds on T7, T8, T9; a
final whole-branch review + one fix wave, re-review clean.
Checks @ 741117d: vitest 440/440 (46 files, 0 skipped), `npm run build` OK. Frontend only — no
Python, server, DB or migration change.
Manual browser check PASSED 2026-11-28 (user, test site @ 5610bdf) — all items except a too-large-to-upload save (not tried).

## Final decisions (user, 2026-11-27)
- Mark-up is carried as a flattened snapshot, full size; "Include mark-up" toggle default on.
- A background with margin mark-up grows to include it (transparent around the image).

## Notable rulings made during execution (see final chat report for the full list)
- Promote with a flipped layer: plan's `flipX ^= P.flipX` was wrong; others keep their flip.
- PuzzleDrawer now sets closeOnEscape={!childModalOpen} (fixes Esc closing the drawer under the
  overlay AND under the mark-up modal).
- Editor shortcuts are scoped by `keyScope` (lib/overlay/load.ts): text fields keep all keys;
  focused controls keep their own keys but undo/redo/copy and Esc-deselect still work.

## Deferred minors (shipping as is)
Held-key keyup mid pointer-drag ends the drag's gesture; other keys mid-hold fold into the
hold's undo step; paste during initial load can become the background; Tab from the canvas
always cycles layers; stale cropDraft after undo in crop mode; picker bgId not re-defaulted if
detached; checkerboard scales with zoom; file-structure in plan lacks crop.ts / overlayExport.ts.

## Next steps
1. User: manual checklist on a desktop browser (needs a build served — test site after push,
   or local dev).
2. Merge-check: `frontend/src/components/PuzzleDrawer.tsx` is also edited on `multiple-answers`
   (31 commits, unmerged) — expect a small conflict there.
3. ff-merge image-overlay → staging, then push (push = deploy to test; agents can push staging).

## Scratch
- `.superpowers/sdd/2026-11-27-image-overlay/` — SDD ledger, briefs, reports (gitignored);
  delete after merge.
- frontend/node_modules is a symlink to the main checkout.
