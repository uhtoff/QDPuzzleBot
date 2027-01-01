# Notes for Chrome Web Store reviewers (draft)

> Superseded for setup by `reviewer-setup-playbook.md` (Part G holds the text to paste into the Store's Test instructions tab).

Puzzle Chat is a companion to a self-hosted web app (the Puzzbot dashboard) used by puzzle-hunt teams. It does nothing useful without an account on that dashboard, so a test account is provided.

## Test account (USER MUST PROVIDE)
- Dashboard URL: <TEST DASHBOARD ORIGIN, e.g. https://example.com>
- Username: <TEST USERNAME / login method>
- Password / login instructions: <TEST CREDENTIALS>
- Discord server invite (if reviewers need to post): <TEST SERVER INVITE>
- A test hunt with at least one puzzle whose Google Sheet is viewable by the link: <SHEET URL>
- The test account must be logged in to Discord-linked dashboard features as needed: <NOTES>

## Steps
1. Install the extension. Open its options page (right-click the toolbar icon, Options).
2. Enter the dashboard URL above and press Save. Accept the host-permission prompt (this is the optional dashboard-origin permission).
3. Log in to the dashboard in a normal tab using the test account.
4. Open the test puzzle's Google Sheet (link above) in a tab. The sheet must open at docs.google.com/spreadsheets/.
5. Click the Puzzle Chat toolbar icon to open the side panel. It shows the puzzle's chat. Type a message and send it; it appears in the panel and in the linked Discord channel.
6. Optional: on the options page tick a "Desktop notifications" box (Solves, or Chat messages); Chrome asks for the optional notifications permission. Send a message from Discord (with Chat messages ticked) to see a notification.
7. Optional: on the dashboard, use "Work on this puzzle" on a puzzle: the extension opens or focuses the sheet tab. "Open puzzle as a tab group" instead opens the puzzle's sheet and hunt page in a group named after the puzzle.
8. Optional: on a hunt site's puzzle page, press the toolbar button and press Allow in the panel banner to grant that site (Chrome shows the permission prompt). The test hunt needs at least 3 puzzles with URLs on the allowed site before its pages match. Open another page of that site by hand: the panel shows the puzzle's chat. "Not this puzzle?" opens the picker.
9. Optional: the panel header shows Spreadsheet, Discord, Puzzle page and Reference sheet icons; each switches to a tab already on it rather than opening another. The first Discord click asks for permission to see discord.com tabs (Chrome shows the prompt).

## Notes
- The extension reads only the address (URL) of Google Sheets tabs (via the docs.google.com/spreadsheets host permission); it never reads sheet contents.
- activeTab: reads the current tab's address and title only when the user presses the toolbar button, the right-click item ("Link this page to...") or the keyboard shortcut (Alt+Shift+L), to link that page to a puzzle or a group of puzzles; that address and title are sent to the dashboard when the picker opens (before the user chooses, even if they cancel). If the user right-clicked a link, that link's address is sent instead of the page's, and any text the user has selected is sent as the title. contextMenus provides that right-click item; commands provides the shortcut.
- Optional host permission `https://*/*` (hunt sites): requested per hunt site (`https://*.<site>/*`) from an Allow button in the panel banner or Options, never at install. It lets the extension read the addresses of tabs on that site (never page content) and match them to puzzles in the browser. An address and title are sent to the dashboard only when the user corrects a match or uses the picker, and are then logged. A site can be removed in Options or the browser's extension settings.
- Optional host permission `https://*/*` (Discord tabs, 1.6.0): requested for `https://discord.com/*` only from the user's first click on the panel header's Discord link, never at install. With it the extension reads the addresses of discord.com tabs, never their content, to switch to a tab already on that channel (or move an open Discord tab to it) instead of opening another tab. Nothing is sent anywhere. Declined, each click opens a new tab and it is not asked again. It can be removed in the browser's extension settings.
- If the side panel shows "log in", log in to the dashboard in the same browser profile.
- No remote code is loaded; all scripts are in the package.
