# Set a puzzle's URL from its page — phase 1 design

Date: 2026-11-30. Roadmap row: `docs/PLANS.md`, "Extension: set a puzzle's URL from its page"
(holds the background and the later phases; this doc covers phase 1 only).

## Why

On hunts that aren't gph-site, the URL `create_puzzle` guesses (`hunt.url` + `/{puzzle_prefix}/` +
slug) is often wrong. A wrong URL breaks everything leaning on it: the dashboard's "Puzzle page"
link (which opens through the extension and keeps the chat beside the page), Close solved, and the
remembered-pages chat. Fixing URLs one by one on the dashboard is laborious. A solver who is on the
real puzzle page should be able to say "this is the page for X" in a couple of clicks; one correct
URL then works for everyone.

## Goals

- From a hunt's puzzle page (HTML or PDF), set a puzzle's URL to that page in one or two clicks.
- The right puzzle is usually at the top of the list.
- No new install-time permission warning (no re-approval on update).

- Part 2: a good link set by one team reaches the other teams on the same multi-team hunt.

## Non-goals (later phases, see the roadmap row)

- 1b: "Show chat for this page" menu item.
- 2: automatic chat on every page of a puzzle (id/key matching, per-site host grant).
- Linking a page to a group (only puzzles in phase 1).
- Any new hunt setting.

## Anti-goals

- Silently overwriting a puzzle's hand-set URL.
- A toolbar button that opens/closes the panel on some tabs and does something else on others.
- A second copy of the URL-guess logic.

## Approaches considered

- **A. Server decides (CHOSEN by user).** New route takes page URL + title, returns the likely hunt
  and its puzzles ranked; the extension renders and calls the existing set-URL route. All matching
  data (hunt URLs, hosts learned from puzzle URLs across all active hunts, the guess function) is
  server-side; Python + pytest; old extensions never call it, so no version gate; the dashboard can
  reuse it. Cost: the page URL reaches our server, only on a user's press.
- B. Extension decides: flag on the existing puzzle list, extension fetches every active hunt's
  puzzles per press and matches in JS. Rejected: N fetches per press, matching logic away from the
  URL code it mirrors, changes a route old extensions read.
- C. Split (server picks hunt, extension ranks). Rejected: two homes for matching, no gain.

## Decided behaviour

### Entry points (all grant `activeTab`, no install warning)

1. **Toolbar button** (user's design). It no longer toggles the panel:
   - panel closed → open it; if the active tab is not recognised, go straight to the picker for it.
   - panel open, tab not recognised → the picker for this tab.
   - panel open, tab is a remembered puzzle page → offer "Link this page to a different puzzle".
   - panel open, tab is a sheet or a dashboard board → nothing new.
   - The panel closes with the browser's own X (Chrome side panel / Firefox sidebar).
   - Chrome: stop `setPanelBehavior({openPanelOnActionClick: true})` (`extension/src/lib/panelHost.js`)
     and call `sidePanel.open()` from `action.onClicked` before any await (allowed in Chrome 116+, our
     minimum). Firefox: `sidebarAction.open()` instead of `toggle()`, also before any await.
   - "Is the panel open in this window" = the background's existing `ports` map (port → windowId).
2. **Right-click item** "This is the page for…", `contexts: ["page", "link"]`. On a link it uses
   `linkUrl` (e.g. the PDF link on a Puzzle Boat showPuzzle page); title is the link text if
   available, else the tab title. Opens the panel if closed. (`contextMenus`; Firefox accepts it as
   an alias of `menus` — verify.)
3. **Keyboard shortcut** (`commands`), same as the toolbar press. Suggested default left to the
   builder (must not clash with Chrome/Firefox defaults); users can rebind.

### Panel states

- Unrecognised tab, no grant yet: "This page isn't linked to a puzzle. Press the toolbar button to
  link it." Must read sensibly on Gmail etc. too — the extension can't tell those apart without the
  press.
- Picker: hunt name (with a way to change hunt), a filter box, then the ranked list. Picking a puzzle:
  - its URL is blank or still the guess → set it.
  - otherwise → confirm "Puzzle X already links to ‹url›. Replace it?".
- After a successful set, the tab becomes that puzzle's remembered page (`pageTabs.add(tabId,
  puzzle's sheet)`, as `openPage` does) and the panel shows its chat.
- **Right-click on a link (user, 2026-11-30):** the saved URL is `linkUrl`. The link opens in a new
  tab beside the current one (like `openPage`), that tab is remembered for the puzzle and becomes
  active with its chat. The tab the link was on (e.g. Puzzle Boat's showPuzzle page — the answer/hint
  page) is ALSO remembered for the same puzzle, so its chat shows there too. Solvers mostly sit on
  the PDF; the showPuzzle page is secondary. Consequence (accepted, my call): Close solved closes
  both tabs once the puzzle is solved.
- **Puzzle without a sheet (my call):** the URL is still set; there is no chat to bind, so the panel
  says "Linked" and stays where it was (and a link is still opened in a new tab).
- No hunt matched → "Which hunt is this page for?" listing the user's active hunts, then the picker.

### Which hunt (server)

Among the user's visible, unarchived hunts, in order:
1. Longest path-prefix match of the page URL on the hunt URL's directory (`…/island10/index.php`
   scopes `…/island10/`). Strip `www.` on both sides. **A tie (my call)** — e.g. the same hunt on two
   team servers the user can see — is no match: fall through to 3/4, and the chooser lists the tied
   hunts first. A wrong pick would write onto another team's puzzle.
2. Else the unique active hunt whose **sites** include the page's host. A hunt's sites = its URL's
   host + every host its puzzles' **hand-set** stored URLs use (`url_is_guess` false; learned, not
   configured — my call: a wrong hunt URL must not make guessed hosts look learned). Never count shared
   hosts (Google Docs/Drive, Dropbox, YouTube, …: a fixed denylist). A host used by two active hunts
   is not unique.
3. Else a hint from the extension: the hunt of the tab's group / last-viewed puzzle, if it sends one.
4. Else none → the panel asks.

### Ranking (server)

- Tier 1: puzzles whose URL is blank or equals what the hunt's current settings would derive
  (`url_is_guess`). Tier 2: the rest.
- Within a tier: fuzzy match of the page title (and URL's last path segment) against puzzle names,
  best first. Then unsolved before solved, then name. Solved puzzles are included (my call); the
  replace-confirm guards their URLs.
- Compare URLs normalised: scheme, `www.`, trailing slash, query and fragment ignored for the guess
  check. A hunt whose prefix/separator changed after puzzles were made shows those puzzles as
  hand-set — accepted.

### Server

- Extract the guess from `PuzzleService.create_puzzle` (`bot/core/puzzle_service.py` ~4633) into one
  function (e.g. in `bot/utils/urls.py`: `guess_puzzle_url(hunt_url, prefix, sep, name)`); both
  `create_puzzle` and the new route call it.
- New GET route (e.g. `/api/page-match?url=…&title=…&hunt_uid=<hint>`, `@login_required`, visibility
  as `/api/hunts`): returns `{hunt: {uid, name} | null, hunts: [active hunts for the chooser],
  puzzles: [{id, name, url, url_is_guess, solved, sheet_url, …}] ranked}`. With an explicit
  `hunt_uid` it skips detection and ranks that hunt.
- Write: the existing `POST /puzzles/<id>/link` (`bot/web/actions.py` ~893, no role gate, audits,
  refreshes pinned info). The replace-confirm is client-side.

### Part 2 — share good links across teams (user, 2026-11-30)

Server-only; works whatever set the URL. Built after the picker, in the same design.

- **Scope:** only between hunts on the same multi-team hunt (`multi_team_members` →
  `multi_team_hunts`, migration 053). Never between unrelated hunts that share a site.
- **Push (on set):** when a puzzle gets a hand-set URL through the shared seam
  `PuzzleService.set_puzzle_url` (`bot/core/puzzle_service.py` ~3809 — extension, dashboard edit and
  `!link` all reach it), for each other member hunt find the puzzle with the same name; if its URL is
  blank or still that hunt's guess, set the same URL on it (sheet update + pinned-info refresh as a
  normal set would do). A hand-set URL on the other side is never overwritten. Setting a URL that is
  itself the guess (or blank) shares nothing.
- **Pull (on create):** `create_puzzle`, before using the guess, looks for a same-name puzzle in
  another member hunt with a hand-set URL and uses that instead. Probably the more valuable half: most
  teams create a puzzle after another team has fixed it.
- **Name match:** same as the duplicate-name rule — names only, case/accent-insensitive via the
  `puzzles.name` collation (`utf8mb4_general_ci`), i.e. a SQL equality on name.
- **No spoiler:** a URL only lands on a puzzle the other team has already created, so it never reveals
  an unlocked puzzle.
- **Quiet:** no Discord announcement; an audit-log entry per copied URL (my call).
- **Known risk (accepted):** a site with team-specific URL tokens would hand over a link that doesn't
  work for the other team; they fix it by setting their own, which is then never overwritten.
- **Multi-team ties in the picker** (part 1, unchanged): an organiser/hub admin who sees several team
  hunts of one multi-team hunt gets the "which hunt" question, with those hunts listed first.

## Constraints

- Manifest additions: `activeTab`, `contextMenus`, `commands` — none carries an install warning.
  Firefox manifest is derived (`extension/scripts/firefoxManifest.js`).
- Ships in the next extension version (1.3.1 is unreleased; Russ decides whether it becomes 1.4.0).
- Background must not await before `sidePanel.open()` / `sidebarAction.open()` in a gesture handler.
- Tests: pytest for the guess extraction (create_puzzle output unchanged), hunt detection and
  ranking, and part 2 (push on set, pull on create, never overwriting a hand-set URL, never
  crossing to a hunt outside the multi-team hunt); extension unit tests (vitest, `extension/test/`) for the pure parts (panel host
  behaviour, menu → message wiring).

## Left to the builder

- Exact route path/name and payload field names beyond those above.
- Fuzzy-match method (token overlap or difflib-style ratio; keep it simple, deterministic).
- The shared-host denylist contents.
- Default keyboard shortcut.
- Panel layout details of the picker, within the dashboard's existing look.

## To verify while building

- Chrome grants `activeTab` on an `action.onClicked` press when the panel is already open.
- Extension context-menu items inside Chrome's / Firefox's native PDF viewer (probably absent; the
  toolbar and shortcut cover PDFs).
- Firefox accepts `contextMenus` in the derived manifest.
