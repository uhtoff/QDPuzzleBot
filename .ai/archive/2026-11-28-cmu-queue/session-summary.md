# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot (branch staging)
Started: 2026-11-27
Status: paused — fix(dashboard): the Complete badge isn't upper-cased ("1st of 5", not "1ST OF 5") @ 5899713

<!-- worktree-census: maintained by stamp-handoff-status.sh, do not hand-edit -->
## Parallel worktrees — auto-maintained, read before starting work

Another session may be mid-task in these. A worktree ahead of `main` holds work that exists
nowhere else: its own `.ai/active/` is gitignored, and nothing is shared until it wraps into
`.ai/archive/`. Check one before rebuilding anything it may already have done, and harvest it
before deleting it — including its untracked `.ai/active/` notes.

- `bridge-cse_01AJEeohhMGJzbFiYzMgPP2p` (worktree-bridge-cse_01AJEeohhMGJzbFiYzMgPP2p, 1 ahead of main) — last commit 2026-11-27 06:15: plans: in-process memo for the dashboard Drive-share check (follow-up to PR #4)
- `bridge-cse_01AJEeoiXBMzftxvxmodmB4d` (multiple-answers, 31 ahead of main) — last commit 2026-11-26 21:20: feat(answers): join with ' / ' when an answer holds a '/'
- `bridge-cse_01AJEeoirxkSJS58TFPBq8CM` (ext-tab-reuse, 0 ahead of main) — last commit 2026-11-27 16:10: fix(extension): a foreground tab is folded whatever its opener
- `bridge-cse_01AJEeojqyz2NtTEHJxCPLUx` (unread-list, 0 ahead of main) — last commit 2026-11-24 11:19: feat(extension): unread puzzles list, peek bar and solved rows in the panel
- `compact-header` (board-tidy, 0 ahead of main) — last commit 2026-11-12 22:12: feat(manage): Manage view becomes one column of matching sections; danger zone last
- `image-overlay` (detached, 1 ahead of main) — last commit 2026-11-28 18:03: docs(overlay): bring mark-up in as a flattened snapshot, toggle per image
- `image-tools` (0 ahead of main) — last commit 2026-11-27 15:02: fix(dashboard): one notice for a link to a deleted puzzle
- `matrix-spike` (3 ahead of main) — last commit 2026-07-31 17:59: docs(spike): park the matrix spike with an honest resume note
- `pdf-transcribe` (195 ahead of main) — last commit 2026-09-05 09:10: docs: round eighteen -- prose first, padded clues
- `voice` (0 ahead of main) — last commit 2026-11-08 13:08: fix(voice): voice cleanup turns per-puzzle voice off; !update_settings refuses every field the generic commit skips
- `working-3` (0 ahead of main) — last commit 2026-11-08 10:14: feat: remind at hunt creation when the server gates the organiser tier
<!-- /worktree-census -->

## Goal

A queue of dashboard/extension improvements raised during CMU (2026-11-27/28), worked
one at a time on `staging`. Live = `main`; the user pushes main themselves.

## State of play (2026-11-28)

- Live `main` = ff3eb59 pushed by user; ship commit 6999411 (group solved dividers) built
  on local main — check `git ls-remote origin main` to see whether the user pushed it.
- Chrome 1.2.2 in review. When Chrome PUBLISHES 1.2.2: add a 1.2.2 line to
  frontend/public/extension/versions.json + latest 1.2.2, ship.
- staging PUSHED 2026-11-28 at 10b64e4: be6ecdf (convert race), c60ce35 (drawer address +
  GET /api/puzzles/<id>/chat), a6e1d2c (extension follows drawer, 1.3), c2a46da (Arrange
  "Converting to X…" indicator), 10b64e4 (versions.json latest 1.2.2). User to test; the
  extension part needs a dev build (ask which machine).
- 1.2.2 passed Chrome. One-file ship commit bf37512 on local main (versions.json only,
  parent live 6999411) for the user to push.

## Queue

1. DONE (be6ecdf, unpushed): group change-type can't promote twice (group_lock + re-read
   under lock + `_group_type_done` no-op; half-done promote still retried).
2. DONE (c60ce35 + a6e1d2c, unpushed, untested in a browser): extension follows the drawer.
   `&image=` was dropped from scope (chat only needs the puzzle); Back does NOT close the
   drawer (address is replaced, not pushed). Original notes:
   - Dashboard: while a puzzle's drawer is open the board URL carries `?puzzle=<id>`
     (+ `&image=<media id>` while marking up one of its images); closing removes it.
     Today `?puzzle=` is a deep link consumed and cleared (HuntBoard.tsx ~315–358, the
     `setSearchParams({}, {replace:true})`). Back button closes the drawer.
   - Server: new endpoint returning a puzzle's chat by id, same shape as
     `/api/puzzles/by-sheet` and `/api/hunts/<uid>/chat` (bot/web/api.py ~202, ~243).
   - Extension: refreshTab (background.js ~664) — on a hunt board with `?puzzle=`, look
     up that puzzle's chat; without it, the hunt general channel. parseHuntBoardUrl
     (lib/origin.js) ignores the query today. Older extensions keep showing general.
   - Evidence-image markup: leave the panel as it was.
   - Release as extension 1.3 (carries d7b393e tab fix). Dashboard part can ship first.
3. DONE 2ade02f (local, unpushed): image captions (spec in current-spec.md). Migration 068
   needs its pre-flight on test (and later live) before pushing. Original notes —
   SPEC from user: the note belongs to the PICTURE (media row, not
   puzzle_images), it's a caption, markdown (Discord markdown like puzzle notes —
   frontend/src/lib/discordMarkdown.ts), shown in ALL THREE places: the drawer, the
   markup view, and the pinned info message in Discord. Needs a migration (media.caption)
   — remember MariaDB/MySQL-8 compatible syntax and pre-flight notes in the header.
4. Markup: DONE locally (unpushed) 04da164 text lands where typed (editor offset by its
   padding/border), da3e296 caption header aligned; 5945131 Escape fix PUSHED.
   DONE (local, unpushed): 77d1210 server move/retext, 3077a6f Move tool + double-click
   text edit (frontend by a sonnet subagent, reviewed). Pushed: 04da164, da3e296.
   Was: MOVE tool (all mark kinds) + DOUBLE-CLICK a text mark to edit (user wants
   both). No undo for moves. Server: markup.update_mark(style=None,text=None,points=None),
   None = unchanged, points validated by parse_mark with the existing kind/size/text;
   MediaMarkupDb.update gains shape. Client: Tool "move" (key 7, after Erase), hit-test
   extracted from eraseAt into canvasMath, drag offset preview, PATCH {points} on release.
   STAMPS DONE (local, unpushed): 44de771 server kind "stamp", 1672f96 frontend (sonnet
   subagent, reviewed) + user guide. Was: NEXT AFTER: STAMPS tool (new mark kind "stamp": ○ ● ■ ✕ · ★ ✓, centred, size slider,
   colour; ○/● keep white/black fill; USER: white and black circles the SAME SIZE by default)
   — list awaiting user confirmation. Original note: Not investigated yet. CHECK the `image-overlay` worktree first (another
   session, 16 ahead of main, overlay work) — it may already touch markup.
5. Queued for extension 1.3: d7b393e (board reuse leaves a moved-on tab alone).
6. Multi-team "complete" feedback (mod request) — MULTI-TEAM ONLY (user). (a) congrats message
   in the TEAM server's general channel, sent from multi_team.set_complete (shared by
   dashboard switch + hub Team servers page), only on marking complete; (b) a "Complete"
   badge in the hunt board header for everyone. DONE 16c1f87 (local, unpushed): message names
   earlier finishers + place; badge "Complete · 3rd of 5" (no names); no congrats for an
   archived hunt (archive-to-hub marks complete after re-homing channel_id to the hub).

## Rules learned this session

- Push to staging only when the user says; every push restarts the test bot.
- Ship commits: `git commit-tree staging^{tree} -p main -p staging` + update-ref, after CI
  green on staging's head; the user pushes main.
- Ask which machine before giving unpack commands (stetson vs fedora folders differ).

## 2026-11-28 late
- staging pushed to 5899713. User-tested on test: group convert + indicator, drawer address +
  extension follows drawer (stetson dev build), multi-team complete message + badge, captions,
  text placement/Escape, Move + double-click edit, Stamps. Follow-ups pushed: white circle ring,
  text/stamp stacking order, Stamp -> black, [text](<url>) links, badge not upper-cased.
- Live = bf37512 (1.2.2 notice). Next: ship staging to live (068 pre-flighted on live), and
  extension 1.3 release when the user wants (manifest bump is the release step).

## 2026-11-28 end — handoff
- LIVE = 28ad37b == staging 5899713. 068 verified on live. Everything in this session's queue
  shipped except extension 1.3 (manifest bump + stores + xpi + versions.json after Chrome).
- USER'S NEXT ORDER (other worktrees): 1) merge `image-overlay` (built, awaiting the user's
  manual checklist; expect small conflicts in PuzzleImages.tsx, PuzzleDrawer.tsx,
  MarkupCanvas.tsx — this session changed all three, and MarkupCanvas/markupSnapshot gained
  stamps + Move), 2) PR #4 (`pr-4`): fix revoke order in drive_sharing.revoke_user_active_shares
  (delete the record only after the Drive revoke succeeds) AND renumber its migration — 066 is
  also used by `multiple-answers`; 067 and 068 are live, so the next free number is 069.
- This .ai/active/ can be archived to .ai/archive/2026-11-28-cmu-queue/ when the user agrees.
