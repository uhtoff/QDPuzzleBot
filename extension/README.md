# Puzzle Chat extension

A Chrome (Manifest V3) extension that puts the Discord channel of the puzzle you are
looking at in a side panel next to the Google Sheet, and adds a few dashboard buttons for
opening puzzles. It talks to the puzzbot dashboard using your existing dashboard login; it
holds no Discord credentials of its own. Design: `docs/superpowers/specs/2026-11-07-puzzle-chat-extension-design.md`.
For the user-facing description see the "Puzzle Chat — the browser extension" chapter of `docs/user-guide.md`.
It also runs in Firefox; see "Firefox" below.

Requires Chrome 116 or later.

## Install from the Chrome Web Store

Team members install the published build from the Store: <https://chromewebstore.google.com/detail/jadkkcgfeaadaobdmcgcafikblnkiand>. It is unlisted, so it
is reachable only by that link, not by searching the Store.

## Install (unpacked)

1. Open `chrome://extensions`, switch on **Developer mode**.
2. **Load unpacked** and pick this `extension/` folder.
3. Note the extension **ID** shown on its card. For an unpacked extension it depends on the
   folder path (unless a `"key"` is added to the manifest), so it differs between machines.
4. Add that ID to the server (see below), then restart the bot.
5. Open the extension's **Options** and check the dashboard origin.
6. Be logged in to the dashboard in the same Chrome profile (the extension reuses that session).

## Firefox

Team install link (signed by Mozilla, self-updating):
<https://quarantinedecrypters.com/extension/puzzle-chat-firefox-1.9.0.xpi>

The same source runs in desktop Firefox 140 or later (not Firefox for Android, which has no
sidebar). `manifest.json` is the Chrome manifest; the Firefox one is generated from it by
`scripts/firefoxManifest.js` at package time, so never edit a copy under `dist/`.

- **Try it locally:** `bash package.sh firefox` on the build host (it also runs Mozilla's
  linter, `web-ext lint`, and stops on any error; `npm run lint:firefox` re-runs it alone).
  Copy the zip to the machine you test on, e.g. from PowerShell:
  `scp <user>@<build-host>:projects/puzzbot/extension/dist/puzzle-chat-firefox-<version>.zip $HOME\`.
  In Firefox there, open `about:debugging#/runtime/this-firefox`, **Load Temporary
  Add-on…** and pick the zip itself (no unpacking needed). It stays loaded until Firefox
  restarts. After a rebuild, **Remove** the add-on, copy the zip again (Firefox holds the
  loaded zip open, so copying over it first fails) and load the new zip; **Reload** re-reads
  the old file. **Remove** uninstalls it, which drops its settings and granted access: open
  Options again, set the dashboard address (e.g. the test site) and allow access, or hunt
  boards show "Not a puzzle sheet." and the unread list stays empty.
- **Release:** upload `dist/puzzle-chat-firefox-<version>.zip` to addons.mozilla.org as an
  **unlisted** add-on (Mozilla signs it; it is not searchable). Notes for the submission
  form: `store/amo-notes.md`. Then publish the signed file from the live dashboard:
  1. Save it as `frontend/public/extension/puzzle-chat-firefox-<version>.xpi`.
  2. Add `{"version": "<version>", "update_link": "https://quarantinedecrypters.com/extension/puzzle-chat-firefox-<version>.xpi", "update_hash": "sha256:<sha256sum of the .xpi>"}`
     to the `updates` list in `frontend/public/extension/firefox-updates.json`
     (`test/firefoxUpdates.test.js` checks the shape).
  3. Ship to live. The team installs from that `.xpi` link once; after that Firefox
     updates itself, because the manifest's `update_url` (set in `scripts/firefoxManifest.js`)
     points at `firefox-updates.json`. Unlisted add-ons get no updates from AMO itself.
- **Server:** nothing to configure. Firefox gives every install its own random
  `moz-extension://<uuid>` origin, so it cannot be listed; the server accepts any well-formed
  one instead (a web page can never send that origin). `web.extension_origins` is for
  Chrome only.
- **Differences from Chrome:** the toolbar button opens the sidebar and offers to link the page. Firefox only opens a
  sidebar from a click on the extension's own button, so **Work on this puzzle** and
  notification clicks switch to the tab but cannot open the sidebar; open it yourself.
  Firefox lets you revoke the Google Sheets permission in `about:addons`; the Options page
  then shows an **Allow access to Google Sheets** button.

## Options

- **Dashboard origin** - defaults to `https://quarantinedecrypters.com` (live). The test
  instance is `https://puzzbot.com`. Saving asks Chrome for permission to that origin; if you
  refuse, the origin is not saved. https only, no path.
- **Hunt sites** - the active hunts' sites (from the dashboard), each with an Allow or
  Remove button (`https://*.<site>/*`). Allowing asks for the optional
  host permission, only from a click here or on the panel banner, never at install. On allowed
  sites every page of a puzzle shows that puzzle's chat. Smoke test: allow a site from the
  panel banner; open a puzzle's PDF by hand and the chat appears; "Not this puzzle?" then
  "Show its chat here" overrides the page; Close solved closes the hand-opened page of a
  solved puzzle.
- **Desktop notifications** - two switches, both off by default (turning either on asks
  for the optional notifications permission; turning both off gives it back):
  - **Solves**: every puzzle solved in a hunt the extension is following (one with a tab
    open, or the panel's hunt), once per puzzle even though the bot announces it in the
    puzzle and in each meta it feeds. Clicking one goes to the puzzle's tab, or opens its
    sheet (the hunt board for a puzzle without one). The user guide recommends this on.
  - **Chat messages**: people's messages in puzzles you have open in a tab, unless the
    panel is showing that chat. The user guide recommends this off: the unread list
    already shows them.
  An older single "notifications" setting carries over to both.

## Server config: `web.extension_origins`

The live chat connection is a websocket, and the server checks its `Origin` header. The
extension's origin is `chrome-extension://<extension id>`, which is not the dashboard's
origin, so it must be listed explicitly in the `web` block of `config.json`:

```jsonc
"web": {
  // ...existing dashboard keys...
  "extension_origins": ["chrome-extension://abcdefghijklmnopabcdefghijklmnop"]
}
```

- Exact origins only; there is no wildcard. Default is `[]`.
- Without an entry the extension's live connection is refused (the panel cannot get live
  messages).
- Editing `config.json` needs a bot restart.
- Each distinct extension ID needs its own entry. For team installs, list the Chrome Web
  Store ID (below) rather than everyone's unpacked ID.
- Chrome only. Firefox origins (`moz-extension://<uuid>`) are accepted without an entry
  (see "Firefox" above).

## Using it

- Chrome cannot open the side panel by itself: click the extension icon. Once open (and pinned)
  the panel follows the active tab. A tab that is not a known puzzle sheet says it isn't linked,
  except a hunt puzzle page the extension opened ("Open puzzle as a tab group", or the
  dashboard's "Puzzle page" link), which shows its puzzle's chat. With this copy installed
  a plain click on the dashboard's "Puzzle page" link (`openPage`) goes through the
  extension; ctrl/cmd/shift/middle clicks stay ordinary links.
- **Group pages (1.9.0).** A page linked to a group shows the group's general chat, even when it is
  also a puzzle's link. The link list ("Link this page to…") mixes puzzles and groups
  (`pickerRows`), and a saved link is written into the key table at once (`applyLink` in
  `lib/pageKeys.js`), so the chat shows without waiting for the table to reload.
- The panel header's Spreadsheet, Discord, Puzzle page (1.6.0) and Reference sheet (1.9.0) icons reuse a tab already on
  them (`openLink` in the background; `lib/linkTabs.js` picks the tab, the puzzle page goes
  through `openPage`). Discord tabs are readable only once `https://discord.com/*` is granted:
  the panel asks on the first Discord click (remembered as `discordTabsAsked`, so a decline is
  not asked again). Smoke test: click each icon twice; the second click switches, not opens.
- Tabs-mode hunts: the chat panel follows the `#gid` of the sheet tab. A new tab folds only
  into a tab already showing the same sheet (spreadsheet and gid, read from both tabs' live
  URLs); a link to another sheet opens normally.
- The hunt's own spreadsheet on a tab that is no puzzle's (Reference, Meta Matching) shows
  the hunt's general chat, as the dashboard's hunt board does. The lookup asks for this with
  `hunt_sheets=1` on `/api/puzzles/by-sheet`; the server then answers with the hunt
  (`hunt_sheet: true`) instead of a 404. In tabs mode a puzzle's tab of that spreadsheet still
  shows the puzzle.
- Replies go through the bot, which posts via a "Puzzbot relay" webhook under your server
  name and avatar (Discord shows an APP tag). The bot needs **Manage Webhooks** in the puzzle
  channels.
- Dashboard buttons appear only when the extension is installed: "Work on this puzzle" (icon
  on the puzzle row, labelled button in the drawer), "Open puzzle as a tab group" (icon on
  the puzzle row, labelled button in the drawer; opens the puzzle's sheet and hunt page in a
  group named after the puzzle, or focuses that group if it is already open), an icon button
  in each group header ("Open group as a tab group", files-mode hunts only; reuses
  already-open tabs and moves them into the group) and "Close solved tabs" in the board
  header (files-mode sheets; in a tabs hunt, tabs whose live `#gid` is a solved puzzle's
  sheet, always leaving one tab of each spreadsheet; also closes the hunt pages of solved puzzles that the extension
  opened from the dashboard — "Open puzzle as a tab group" or the "Puzzle page" link —
  wherever they have moved, but not pages opened from Discord, the sheet, or with a modified
  click). Opening an already-open puzzle sheet switches to that tab and closes the duplicate
  unless it is the only tab in its window. The same goes for a new tab of the hunt's own
  spreadsheet (a Reference or Meta Matching link) when another tab already shows it on a
  non-puzzle tab: that tab is switched to the link's sheet tab (if it names one) and focused.
  A tab showing a tabs-mode puzzle is never reused for such a link, nor such a link folded
  into it; a tabs-mode puzzle link folds only into a tab on the same sheet (gid). "Open puzzle as a tab group" reuses a group only
  if it holds that puzzle's remembered hunt page, not merely one with the same name (a
  puzzle group's tab group, often named like its meta, holds the meta's sheet); the sheet moves into
  the new puzzle group.
- The content script publishes the dashboard requests it relays (`data-puzzbot-actions` on the
  page, straight from its `ACTIONS` gate), and the dashboard shows each extension button only
  when its request is listed (`extensionSupports` in `frontend/src/lib/extension.ts`). A copy
  that publishes no list is 1.0.0 (`work`, `openRound`, `closeSolved`). So a new button can
  deploy before the extension update that handles it: add its action to `ACTIONS` and gate
  the button on it.
- Replies over 2000 characters, or from timed-out members, are refused.

Known limitation: your first panel reply may show the default Discord avatar in the
panel/dashboard transcript (Discord had not cached the avatar yet); later ones are fine.

## Packaging for the Chrome Web Store

1. Build the package from an explicit include list (manifest, `src/`, icons, `LICENSE-NOTICE.txt` and
   the repository's full `LICENSE`): `cd extension && bash package.sh` writes `dist/puzzle-chat-<version>.zip`.
2. Upload in the Chrome Web Store developer dashboard and publish as **unlisted** (installable
   by link only).
3. Copy the store-assigned extension ID, add `chrome-extension://<that id>` to
   `web.extension_origins`, and restart the bot.

## "Update available" notice

The panel (1.2.1 and later) and the dashboard's hunt page tell people whose copy is older than
the newest **released** version, once per release (dismissing hides it until the next one).
Both read `frontend/public/extension/versions.json`: `latest` and a one-line `adds` per version.
Copies up to 1.2.0 publish no version, so the dashboard takes them as 1.2.0.

**Release step:** once a version is live in the Chrome Web Store (and, for Firefox, its signed
`.xpi` and `firefox-updates.json` entry are on live), add its line to `versions.json` and set
`latest` to it, then ship to live. Never before: people would be told to update to a version
they cannot get. `test/versionsFile.test.js` checks the shape, and that `latest` is never
ahead of `manifest.json`.

## Debugging decisions

The background can log why it folded (or did not fold) a new tab, what Close solved did with each
tab, and how each page was matched. It is off by default. To switch it on, open the extension's
service-worker console (Chrome: `chrome://extensions`, **Inspect views: service worker**; Firefox:
`about:debugging#/runtime/this-firefox`, **Inspect**) and run:

    chrome.storage.local.set({debugDecisions: true})

Each decision is one `console.info` line starting `[pc]`, then its kind and a small object:

- `fold.candidate`, `fold.forfeit`, `fold.queued`, `fold.bail`, `fold.folded`: a new tab's way to a fold, with a `reason` where it stops.
- `close.table` (whether the key-table refetch succeeded), then `close.item` for each tab Close solved considered: `kind`, `tabId`, `url`, `verdict` (`close` or `keep`) and `reason`, then `close.closed` with the `tabIds` it really removed.
- `match`: each page `refreshTab` resolved: `url`, `source`, `kind`, `huntUid`, `puzzleId`.

An address is logged as its origin and path only, never its query or fragment; `query: true` says it had a query string.

The setting persists until you run `chrome.storage.local.set({debugDecisions: false})`; it takes effect at once.

## Tests

`npm install && npm test`.
