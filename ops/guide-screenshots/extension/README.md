# Extension screenshots (panel + Options)

`node ops/guide-screenshots/extension/shoot-extension.mjs [outDir] [shotName]` renders the real
`extension/src/panel.html` / `options.html` in headless Chromium (400x760 @2x; Options 720x620).
Extension files are served by request interception on `https://ext.example`; a fake `chrome` global
(init script) and fixture JSON for the dashboard API supply invented data (Midnight Carnival Hunt).
All other network is blocked. Defaults: outDir `docs/img/userguide`; Playwright via
`import("playwright")` or `$PW_PATH`, Chromium via `$CHROME_PATH` (see `../README.md`).
Writes 20-26 plus `22b-panel-not-this-puzzle-picker` (the panel hides "Not this puzzle?" while the picker is open).
