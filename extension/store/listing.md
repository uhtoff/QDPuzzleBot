# Chrome Web Store listing

Laid out as the developer dashboard's own tabs and boxes (checked against the live form on
2026-12-02, for the 1.5.0 upload). Copy each block into the box it is named for. Anything the
form has no box for is under "Background", at the end.

## Store listing tab

### Title and summary (from the package, not editable in the form)

- Title: Puzzle Chat
- Summary: Chat with your team's Discord puzzle channel from the Google Sheet.
  (the manifest's `description`)

### Description

```text
Puzzle Chat adds a side panel to Chrome that shows the Discord channel for the puzzle you are working on, so you can read and send messages without leaving the page. It follows you from the puzzle's Google Sheet to its page on the hunt site and to the dashboard.

It is a companion to the Puzzbot dashboard used by puzzle-hunt teams. You must have an account on a Puzzbot dashboard and be logged in to it in the same browser.

Features:
- Live chat for the puzzle in the active Google Sheets tab, in a side panel.
- Chat on the puzzle's own pages too: allow a hunt site once and the panel shows the right puzzle's chat on its page, PDF or solution page, however you opened it.
- Link any page to its puzzle or its group from the toolbar button, the right-click menu or Alt+Shift+L, and fix a wrong match in two clicks with "Not this puzzle?".
- Unread list at the top of the panel: which chats in the hunt have new messages, and which were just solved (with the answer and who solved it). Click one to read it without leaving your tab.
- The hunt's general channel in the panel while you have the hunt's board open on the dashboard.
- The puzzle's channel when its drawer is open on the dashboard.
- A group's own page shows the group's general chat.
- The hunt's Reference sheet, one click away on every chat.
- Unread count on the toolbar icon.
- Optional desktop notifications for solves and for new messages, each off by default.
- "Work on this puzzle", "Open puzzle as a tab group" and "Open group as a tab group" buttons on the dashboard open and group the right pages for you.
- Optionally closes a puzzle's tabs once it is marked solved: its sheet, and its pages on hunt sites you have allowed.
- Reuses the dashboard, sheet and puzzle-page tabs you already have open instead of opening duplicates, to keep things tidy.

Puzzle Chat does not read the contents of your spreadsheets or of any page. It only looks at the address of Google Sheets tabs to work out which puzzle you are on, and, for hunt sites you have allowed, the addresses of tabs on those sites.
```

### Other fields

- Category: Communication
- Language: English
- Screenshots (1280x800 or 640x400): `screenshot-1280x800.png`
- Small promo tile (440x280): `promo-440x280.png`
- Support URL / homepage: https://github.com/uhtoff/QDPuzzleBot

## Privacy tab

### Single purpose description

```text
Show and send the team's Discord chat for the puzzle in the open Google Sheet, via the Puzzbot dashboard.
```

### Permission justification

One box per permission the manifest declares (each up to 1,000 characters). There is no box for
`commands`: the keyboard shortcut is not a permission.

- **sidePanel:** displays the chat in Chrome's side panel next to the sheet.
- **tabGroups:** groups and colours a puzzle's tabs, or a puzzle group's sheet tabs, when the user opens them from the dashboard.
- **storage:** saves the user's settings (dashboard address, notification choice, group colours) and short-lived per-session state (which tab maps to which puzzle).
- **scripting:** registers a content script on the user's own dashboard origin only, so the dashboard's buttons can ask the extension to open or focus puzzle sheets.
- **alarms:** wakes the background worker to re-establish the live connection to the dashboard after a network drop and as a periodic watchdog.
- **activeTab:** reads the current tab's address and title only when the user presses the toolbar button, the right-click item or the keyboard shortcut, to link that page to a puzzle or a group of puzzles.
- **contextMenus:** adds the "Link this page to..." right-click item that links the current page to a puzzle or a group of puzzles.
- **notifications:** requested only when the user turns on desktop notifications in the options page.

### Host permission justification

ONE box for every host pattern, required and optional (964 of 1,000 characters):

```text
docs.google.com/spreadsheets: reads only the address of Google Sheets tabs to tell which puzzle each tab is; no sheet content is read or changed. Optional https://*/* is never granted at install. It is requested at runtime only for (1) the dashboard address the user sets in Options (default https://quarantinedecrypters.com), to call its API and live connection; (2) puzzle-hunt sites, one at a time (https://*.<site>/*), when the user presses Allow in the panel or Options; (3) https://discord.com/*, on the user's first click on the panel's Discord link. On hunt sites and Discord only tab addresses are read, never page content: hunt pages are matched to puzzles in the browser, to show that puzzle's chat and close solved puzzles' pages; Discord tabs are reused instead of opening another. An address and title are sent to the dashboard only when the user links a page or corrects a match. Access can be removed in Options or the browser's extension settings.
```

### Data usage (tick-boxes only; the form takes no prose)

| Box | Ticked | Why |
|---|---|---|
| Personally identifiable information | yes | Discord names and avatars shown with messages |
| Health information | no | |
| Financial and payment information | no | |
| Authentication information | yes | acts with the user's dashboard login session (the browser sends the cookie; the extension cannot read it and stores no credentials) |
| Personal communications | yes | shows and sends the team's Discord messages |
| Location | no | |
| Web history | yes | the Sheets tab's spreadsheet id and sheet (gid); which puzzle is in each window's front tab (1.7.0: teammates see a count per puzzle, held in memory only); and a page's address and title when the user links a page or corrects a match |
| User activity | no | no clicks, keystrokes or mouse position |
| Website content | no | the form means text, images or links from inside a page; only addresses and titles are handled |

All three certifications ticked: not sold or transferred outside the approved use cases; not used
for anything unrelated to the single purpose; not used for creditworthiness or lending.

Remote code: none. All code is bundled.

### Privacy policy URL

https://quarantinedecrypters.com/privacy

## Test instructions tab

See `reviewer-setup-playbook.md`, Part G (500-character limit).

## Background (no box on the form)

The fuller account of what is sent, for the privacy policy, reviewer questions and
`amo-notes.md`, which mirrors it for Firefox:

- The Google Sheets spreadsheet id and sheet (gid) of open Sheets tabs are sent to the user's
  dashboard to find the matching puzzle.
- When the user chooses to link a page to a puzzle or a group (toolbar button, right-click item or keyboard
  shortcut), that page's address and title are sent to the dashboard, only on that action. A
  right-clicked link's address is sent instead of the page's, and any text the user has selected is
  sent as the title. On a hunt site the user has allowed, the same happens when they choose "Not this
  puzzle?" or "Choose a puzzle" in the panel, and the dashboard logs the correction.
- On an allowed hunt site, tab addresses are otherwise matched to puzzles inside the browser and
  never sent. Close solved uses them to close hand-opened pages of solved puzzles.
- While signed in to the dashboard, the extension receives live message events for all puzzle
  channels, and the general chats of hunts and groups, the user can see there. They are used only for chat display, unread counts and optional
  notifications, and are kept in memory or session storage only.
- The optional dashboard host permission is asked for the single address the user configures;
  permission for a previously configured address is removed when the address changes.
