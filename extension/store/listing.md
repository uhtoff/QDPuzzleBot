# Chrome Web Store listing (draft)

## Name
Puzzle Chat

## Short description (<=132 chars)
Chat with your team's Discord puzzle channel from the Google Sheet you are solving in.
(86 chars)

## Full description
Puzzle Chat adds a side panel to Chrome that shows the Discord channel for the puzzle in the Google Sheet you currently have open, so you can read and send messages without leaving the sheet.

It is a companion to the Puzzbot dashboard used by puzzle-hunt teams. You must have an account on a Puzzbot dashboard and be logged in to it in the same browser.

Features:
- Live chat for the puzzle in the active Google Sheets tab, in a side panel; also on a puzzle's hunt page when you opened it from the dashboard.
- Unread puzzles list at the top of the panel: which puzzles in the hunt have new messages, and which were just solved (with the answer and who solved it). Click one to read it without leaving your tab.
- The hunt's general channel in the panel while you have the hunt's board open on the dashboard.
- Unread count on the toolbar icon.
- Optional desktop notifications for solves and for new messages, each off by default.
- "Work on this puzzle", "Open puzzle as a tab group" and "Open group as a tab group" buttons on the dashboard open and group the right pages for you.
- Optionally closes puzzle tabs (sheets, and hunt pages opened from the dashboard) once a puzzle is marked solved.

Puzzle Chat does not read the contents of your spreadsheets. It only looks at the address of Google Sheets tabs to work out which puzzle you are on, and, for hunt sites you have allowed, the addresses of tabs on those sites (to show the matching puzzle's chat and to close solved puzzles' pages).

## Single purpose
Show and send the team's Discord chat for the puzzle in the open Google Sheet, via the Puzzbot dashboard.

## Permission justifications
- sidePanel: displays the chat in Chrome's side panel next to the sheet.
- tabGroups: groups and colours a puzzle's tabs, or a puzzle group's sheet tabs, when the user opens them from the dashboard.
- storage: saves the user's settings (dashboard address, notification choice, group colours) and short-lived per-session state (which tab maps to which puzzle).
- scripting: registers a content script on the user's own dashboard origin only, so the dashboard's buttons can ask the extension to open or focus puzzle sheets.
- alarms: wakes the background worker to re-establish the live connection to the dashboard after a network drop and as a periodic watchdog.
- activeTab: reads the current tab's address and title only when the user presses the toolbar button, the right-click item or the keyboard shortcut, to link that page to a puzzle.
- contextMenus: adds the "This is the page for..." right-click item that links the current page to a puzzle.
- commands: the keyboard shortcut (Alt+Shift+L by default) that links the current page to a puzzle.
- Host permission https://docs.google.com/spreadsheets/*: Chrome grants host permissions at the host level (paths are ignored), so the extension technically has access to docs.google.com. Its code only reads the address (URL) of Google Sheets tabs (paths under /spreadsheets/) to tell which puzzle each tab is, and nothing else on docs.google.com. No sheet content is read or modified.
- Optional permission "notifications": requested only when the user turns on desktop notifications in the options page.
- Optional host permission (dashboard origin): requested at runtime for the single dashboard address the user configures (default https://quarantinedecrypters.com), to call its API and open its live connection. Permission for a previously configured address is removed when the address is changed.
- Optional host permission (hunt sites, `https://*/*`): requested per hunt site (`https://*.<site>/*`) from a button in the panel or Options, never at install, so the chat can follow the user to every page of that site. The extension reads only the addresses of tabs on granted sites, never page content, and matches them in the browser. It sends an address and title to the dashboard only when the user corrects a match or uses the picker, and that is logged. Close solved also uses these tab addresses to close hand-opened pages of solved puzzles. The user can remove a site in Options or the browser's extension settings.

## Data use disclosure (Privacy practices tab)
- Collects: Authentication information -- the extension acts with the user's existing dashboard login session (cookies are sent by the browser to the dashboard; the extension cannot read them and stores no credentials).
- Collects: Website content (limited) -- the Google Sheets spreadsheet ID and sheet (gid) of the open Sheets tabs are sent to the user's dashboard to find the matching puzzle. When the user chooses to link a page to a puzzle (toolbar button, right-click item or keyboard shortcut), that page's address (URL) and title are also sent to the user's dashboard (a right-clicked link's address is sent instead of the page's, and any text the user has selected is sent as the title); this happens only on that action. On a hunt site the user has allowed, the same happens when they correct a page's match or use the picker.
- Collects: Personal communications -- the extension displays Discord messages received from the dashboard and sends messages the user types to it.
- Live events: while signed in to the dashboard, the extension receives live message events for all puzzle channels the user can see on the dashboard. They are used only for chat display, unread counts and optional notifications, and are kept in memory / session storage only.
- Not collected: health, financial, location, web history beyond the Sheets IDs above (a page's address and title are sent only when the user presses the toolbar button, uses the right-click item or the shortcut on that page, or, on a hunt site they have allowed, chooses "Not this puzzle?" or "Choose a puzzle" in the panel, as described above), user activity such as keystrokes or mouse position.
- Certifications: data is not sold or transferred to third parties outside approved use cases; not used or transferred for purposes unrelated to the extension's single purpose; not used for creditworthiness or lending.
- Remote code: none. All code is bundled.

## Privacy policy URL
https://quarantinedecrypters.com/privacy

## Other fields to fill in
- Category: Productivity
- Language: English
- Screenshots (1280x800 or 640x400): side panel beside a sheet; options page. Provided by the user.
- Small promo tile 440x280 (optional).
- Support URL / homepage: https://github.com/uhtoff/QDPuzzleBot
