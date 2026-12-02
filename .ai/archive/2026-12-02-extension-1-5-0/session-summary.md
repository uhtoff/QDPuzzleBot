# Session Summary

Tool: Claude Code
Worktree: /home/russ/projects/puzzbot (staging)
Started: 2026-12-01
Status: ready for handoff — 1.5.0 server side LIVE (main c34b22b3 == staging 5ffb8781), Firefox 1.5.0 released; only the versions.json bump after Chrome publishes remains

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

## Goal
Ship Puzzle Chat 1.5.0 (chat on every page of a puzzle via per-site grant; corrections; Close solved for hand-opened pages). 1.4.1 is skipped (user decision 2026-12-01).

## Where it stands (2026-12-02 end of session, verified against git)
- staging local == origin/staging == 2c4ac0d1 (test server). main (live) = 8b7c8a3a, 91 commits behind. Stores on 1.3.0.
- 1.5.0 is fully tested by the user in Chrome and Firefox on 2c4ac0d1. Nothing is uncommitted or unpushed.
- Today's work, in order, with every decision and user test result: .ai/active/test-findings.md from
  "2026-12-02 rethink of 22/23" to the end (findings 22-35 + the second external review). READ IT before touching
  page matching, hunt selection or Close solved.
- Settled rules live in AGENTS.md: "Hunt sites, teams and page matching: what we deliberately do not guard against".
- Last verified: python 5211 passed, basedpyright 0, ruff clean, extension 712 passed / 0 skipped, web-ext lint
  0 errors, both 1.5.0 zips rebuilt in extension/dist from 2c4ac0d1.

## Pre-release review (2026-12-02, after the user's testing)
- Two commits on local staging, NOT pushed (agent push to staging was blocked: it deploys): 3eeb991b (server:
  derive_keys counts token holders once, /api/page-keys one guess pass) and c34eac3c (extension: comment/dead-branch/CSS
  tidy, no behaviour change). Gates after both: python 5211 passed, basedpyright 0, ruff clean, extension 712 / 0 skipped.
- Both 1.5.0 zips in extension/dist rebuilt from c34eac3c (they differ from the user-tested 2c4ac0d1 build only by that tidy).
- Left for the next version (need a click-through): jitter + max wait on createKeyRefresher, merge the three
  panel confirm rows, openPage's double override drop, sameSheet/linkHolders/grantOfferFor helper merges, the
  pageKeys<->linkPicker import cycle, noteWindowHunt rename (needs the user's OK), dead exports needsLookup/isPuzzleUrl.

## Release prep (2026-12-02 evening)
- origin/staging = 71b85ae8 (pushed: 3eeb991b server perf, c34eac3c extension tidy, 71b85ae8 docs). Zips in extension/dist are from c34eac3c.
- Ship commit c34b22b3 on LOCAL main (parents 8b7c8a3a + 5ffb8781, tree == staging, no migrations) for the user to push; it REPLACES 55a33e74 (never pushed). Local staging is 2 ahead of origin: 35dd0fa3 (listing.md as the store form) + 5ffb8781 (signed Firefox 1.5.0 xpi, sha256 dc6c27fa…, firefox-updates.json, README link).
- Store text for 1.5.0 is in extension/store/listing.md (permission justifications + data use changed since the 1.3.0 upload).
- After Chrome publishes: versions.json 1.5.0 line + latest 1.5.0; after AMO signs: xpi + firefox-updates.json entry.

## Open
- Nothing for 1.5.0 except: when the Chrome Web Store PUBLISHES 1.5.0, add a 1.5.0 line to
  frontend/public/extension/versions.json and set `latest` to 1.5.0, then ship.
- Held for the next extension version (need a click-through): jitter + max wait on createKeyRefresher, merge the
  three panel confirm rows, openPage's double override drop, helper merges, the pageKeys<->linkPicker import cycle,
  noteWindowHunt rename (needs the user's OK), dead exports needsLookup/isPuzzleUrl.

## Constraints / gotchas
- Push is a deploy. The Plesk webhook breakage (2026-12-01) was the firewall and is fixed (user, 2026-12-02): no Plesk check needed after a routine push.
- Firefox temporary add-on needs a full Firefox restart to load a new zip; all builds say 1.5.0.
- Decision log: chrome.storage.local.set({debugDecisions:true}) in the service-worker console (Firefox: browser.storage, background console via about:debugging → Inspect).
- Agents cannot push main; the user pushes main (= live deploy).
- Do not start fixes until the user says so.

## Outcome (archived 2026-12-02)
1.5.0 shipped: main c34b22b3 == staging 5ffb8781, live verified (/api/page-keys 401, Firefox xpi served, updates file
lists 1.5.0). Chrome 1.5.0 submitted, in review. Post-mortem lessons went into ~/.config/agent-instructions
shared/design.md (3388d70) and AGENTS.md "Hunt sites, teams and page matching".
