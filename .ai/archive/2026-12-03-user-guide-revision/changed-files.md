# Changed Files

## Git status
Branch guide-revision (from staging e9a6f62e), nothing committed yet.

## Files changed
- docs/user-guide.md — full rewrite and regroup.
- frontend/build-guide.mjs — RENAMED_IDS rewritten, RENAMED_PAGES forwarding stubs, shared forwardPage().
- docs/commands.md — stale wording fixes only.
- extension/README.md — pointer to the guide chapter's new name.
- docs/img/userguide/* — all screenshots regenerated (PNG); four old .jpg removed.
- ops/guide-screenshots/** — the two screenshot scripts, fixtures and READMEs (new).

## Commands run
- `cd frontend && node build-guide.mjs` (needs frontend/node_modules symlinked to the main checkout's)

## Tests not run
- Python suite, basedpyright, extension tests: no code under them changed.

## Current risks
- frontend/node_modules is a symlink to the main checkout: remove before finishing, never commit.

## Later the same day (branch dashboard-oddities, merged into local staging, unpushed)
- frontend/src/components/DragBoard.tsx, pages/HuntList.tsx — wording.
- frontend/src/components/PuzzleDrawer.tsx, HuntInfoPanel.tsx(+test), pages/HuntBoard.tsx — organiser-only controls.
- frontend/src/components/AdminSettingsPanel.tsx, lib/sheetMode.ts(+test) — sheets-mode button follows the server.
- frontend/src/components/AppShellLayout.tsx — phone header menu.
- frontend/src/components/BoardGroup.tsx, MiniPuzzlePanel.tsx, PuzzleRowActions.tsx, hooks/useStackedRows.ts — phone rows.
- frontend/src/components/CreateControls.tsx, lib/groupWording.test.ts — New group dialog starts on Group (on origin/staging).
- docs/user-guide.md and docs/img/userguide/{07,14,15,16}*.png follow those changes.
Tests run: frontend vitest 756 passed, tsc clean. Not run: Python suite, basedpyright, extension tests (no code under them changed by this session; CI ran them green on origin/staging 0d9aeb70).
