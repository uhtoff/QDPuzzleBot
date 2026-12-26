# User-guide screenshots

The pictures in `docs/img/userguide/` are made by these two scripts from the real code with invented
data (the "Midnight Carnival Hunt" in `fixtures.mjs`). Nothing touches a server, Discord or Google.

**Dashboard** (`shoot.mjs`): the built SPA, served by Playwright request interception on
`https://dashboard.example`, with every `/api` call answered from the fixtures and the page marked as
having the current Puzzle Chat installed (the version in `extension/manifest.json`, so the
extension's buttons show and no update banner covers the top of the board).

    cd frontend && npx vite build --outDir /tmp/guide-dist --emptyOutDir   # not `npm run build` (prebuild hook)
    cd .. && DIST=/tmp/guide-dist node ops/guide-screenshots/shoot.mjs     # every shot
    DIST=/tmp/guide-dist node ops/guide-screenshots/shoot.mjs --only 03,05 # some (ids = file number prefix)

**Extension** (`extension/shoot-extension.mjs`): the real `extension/src/panel.html` and `options.html`
with a fake `chrome` global; see `extension/README.md`.

    node ops/guide-screenshots/extension/shoot-extension.mjs [outDir] [shotName]

Playwright is not a project dependency. Where `import("playwright")` fails, set `PW_PATH` to a
playwright module directory and, if its browser is not downloaded, `CHROME_PATH` to a Chromium binary.

**Use the same browser build every time.** The committed pictures are made with Playwright's
default browser, the headless shell (`chromium_headless_shell-*` in `~/.cache/ms-playwright`): set
`PW_PATH` and leave `CHROME_PATH` unset. Pointing `CHROME_PATH` at the full Chromium (`chromium-*`)
spaces every letter slightly tighter, so every picture then differs from the committed one by 1 to 3%
of its pixels and a pixel comparison can no longer say which pictures really changed (2026-12-26).
With the same build a re-run is pixel-identical wherever the UI did not change. The extension
panel's message times follow the clock of the run, so those pictures always differ in the times only.
Other env: `DIST` (built SPA), `OUT` (output directory). In a git worktree with no
`frontend/node_modules`, symlink the main checkout's for the build and remove the link afterwards.

The scripts print any un-mocked `/api` call and console errors: after a UI change, fix those in the
fixtures before trusting a picture. A shot needing its own state clones the fixture in `shoot.mjs`
(13 is the Two-Headed Coin with only HEADS recorded). The clock is frozen, so re-running changes
only what the UI changed.
