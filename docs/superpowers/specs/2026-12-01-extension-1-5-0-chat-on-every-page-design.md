# Extension 1.5.0 — chat on every page of a puzzle (per-site grant) + Close solved for hand-opened pages

> **Partly superseded (2026-12-02).** The rules here for a page that several hunts hold ("ambiguous"
> across all candidate hunts, section 2 and what follows from it in sections 3 and 7) were replaced during
> testing: one current hunt for the whole browser decides the chat, and Close solved acts for the hunt
> whose board it was pressed on. The settled rules, and the facts behind them, are in `AGENTS.md`:
> "Hunt sites, teams and page matching: what we deliberately do not guard against".

**Status:** design, awaiting approval (2026-12-01). Builds on 1.4.1 (`2026-12-01-extension-1-4-1-review-fixes-design.md`).
Background and examples: `docs/PLANS.md`, rows "Extension: set a puzzle's URL from its page" (DECIDED 2026-12-01) and
"Extension: Close solved closes hand-opened puzzle pages" (Option 2).

## Intent

On non-gph hunts a puzzle often has more than one page: Puzzle Boat's `index.php?f=showPuzzle&id=RMPLV` plus
`puzzles/pba_flight_risks_rmplv.pdf`, Puzzle Treks' `puzzle.uri?code=tvqhjt` plus `/pdf/3/tvqhjt.pdf`, CMU's
`/puzzle/31007/view/`. Today the chat only appears beside a page the extension opened itself (or one linked by
hand). Solvers want the puzzle's chat beside **any** page of that puzzle, PDFs included, and they want Close solved to
close the hunt pages they opened by hand. Both need the same thing: to read tab addresses on the hunt's site. The user
chose the per-site permission route ("sod it", 2026-12-01), skipping the one-click-per-page phase 1b.

## Goals

- Once a solver grants a hunt site, every page of a puzzle on it shows that puzzle's chat in the panel, automatically,
  with no click: answer page, PDF, any page whose address repeats the puzzle's id.
- A page that belongs to a group (OOT: `…/oot/younglink/…`) but to no single puzzle shows the group's chat.
- Close solved also closes hand-opened pages of solved puzzles on granted sites.
- A wrong or missing match is fixable in two clicks, without overwriting the puzzle's stored URL unless asked.
- Corrections are logged, so later analysis can find multi-page puzzles and URL patterns the matching misses.

## Non-goals

- Per-puzzle extra-page storage (no new table, no migration). Revisit only if the correction log shows a need.
- Reading page **content**. Only addresses (and the title, as today, on a press).
- Any change for hunts on the dashboard's own origin or Google Sheets (they already work).
- Phase 1b (one-click "Show chat for this page" without a grant) — skipped by decision.

## Anti-goals (failure even if it "works")

- Page addresses streaming to the server. Matching runs in the extension; an address leaves the browser only when the
  solver makes a correction (or uses the existing picker).
- Showing a **wrong** puzzle's chat with confidence. Ambiguity shows nothing (plus the picker offer), never a guess.
- Close solved closing a page it is not sure about (ambiguous, unmatched, the hunt index, a sheet, the dashboard).
- An install-time warning or forced re-approval. `optional_host_permissions` is already `https://*/*`; the manifest's
  permissions do not change.

## Approaches

- **A. Match in the extension (chosen, user 2026-12-01).** The server hands the extension a per-hunt *key table*; the
  extension tokenises each page address on a granted site and looks it up locally. Instant, private, no server load.
- **B. Ask the server per navigation.** Simpler reuse of `page-match`, but every page a solver visits on a hunt site is
  sent to the dashboard (bigger privacy disclosure, a round trip per navigation, server load). Rejected.
- (Opener-tab inheritance — a new tab takes its opener's puzzle — was rejected earlier: a link back to the hunt's puzzle
  list opened in a new tab would wrongly show the chat. User, 2026-11-30.)

## Design

### 1. Key table (server)

New route `GET /api/page-keys` (login required; no role gate — same tier as `page-match`): for **every unarchived hunt
the user can see**, return

```
{ "hunts": [ { "uid", "name", "team", "sites": ["puzzlepeak.net", …],
               "puzzles": [ { "id", "name", "sheet_url", "solved", "keys": ["tvqhjt"] } ],
               "groups":  [ { "id", "name", "target_puzzle_id", "keys": ["younglink"] } ] } ] }
```

- `sites`: the existing `page_match.hunt_sites(hunt_url, hand_set_urls)` (hunt URL host + hosts of hand-set puzzle
  URLs, `www.` stripped, shared hosts like Google Docs/Drive/Dropbox/YouTube excluded).
- **Tokenise** (one rule, pinned, shared by server and extension): take the URL's path and query (not host, not
  fragment), percent-decode, Unicode-normalise NFKD and drop non-ASCII (as `page_match._tokens` already folds), lowercase,
  split on every run of characters outside `[a-z0-9]`, drop empties. *(Builder-check call: both sides must agree on
  hand-typed stored URLs and the browser's encoded `tab.url`.)*
- **Puzzle keys:** tokens of the puzzle's stored URL (only if that URL's host is one of the hunt's sites) that are
  ≥ 4 characters (digits are fine — CMU `31007`), do **not** appear in the hunt URL's own path, and appear in **no
  other** puzzle's stored URL in the hunt. **Guessed URLs count** *(builder-check call)*: on gph-site hunts the guess is
  the real page, so those hunts get key matching and hand-opened Close solved too; a wrong guess yields keys that simply
  never match a real page.
- **Minimum evidence** *(builder-check call)*: a hunt yields keys only once **≥ 3 puzzles** have usable URLs on its
  sites. With one or two URLs, words every page shares (`index`, `showpuzzle`, `puzzle`, `code`) would look unique and
  every page on the site would match — the anti-goal. Below the threshold the hunt is in the table with `sites` and no
  keys (so the grant banner and Options still work).
- **Group keys:** a token (≥ 4 chars, not in the hunt URL's path) that appears in the stored URL of **every member
  that has a usable URL** of exactly one group (≥ 2 such members), and in no puzzle outside that group. Membership = the
  puzzles tagged to the group as the board shows them, any edge kind. *(Builder-check call.)*
- **A group key opens the group's target puzzle's chat** (its meta) — an ordinary puzzle chat the extension already
  knows how to show. A group with **no target** gets no group key (plain-group chats have no extension path today;
  deferred). So `groups[]` carries `{id, name, target_puzzle_id, keys}`. *(Builder-check call.)*
- Logic lives in `bot/core/page_match.py` (pure, unit-tested); the route only gathers rows.
- Puzzles with no usable URL simply have no keys.

### 2. Matching (extension)

Pure module (e.g. `extension/src/lib/pageKeys.js`, unit-tested with the same tokeniser test vectors as the server):

1. Host of the page, `www.` stripped. Candidate hunts = hunts whose `sites` contain it. None → no match.
2. Page tokens (same tokeniser). For each candidate hunt, puzzles with any key in the page tokens.
3. Exactly one puzzle across all candidate hunts → that puzzle. More than one → **ambiguous**.
4. No puzzle: exactly one group (by group keys) → that group's chat. More than one → ambiguous.
5. Otherwise no match.

Result: `{ kind: "puzzle" | "group" | "ambiguous" | "none", hunt_uid, puzzle?|group?, key? }` (`key` = the token that
matched, for logging).

### 3. What the panel shows for a tab (precedence)

`refreshTab` keeps today's order for sheets and the dashboard board. For any other readable `https` URL **on a granted
site**:

1. **Per-page override** — the solver said "Show this puzzle's chat here" for this exact URL (normalised: no fragment,
   no trailing slash) in this tab → that puzzle.
2. **Key match** (§2) → that puzzle or group.
3. **Remembered page tab** (opened by Open puzzle / the Puzzle page link / a 1.4 link) → its puzzle, as today — when
   the key match is `none` **or `ambiguous`** *(builder-check call: no regression for pages the extension opened)*. A
   key match to a puzzle or group wins over it: on a granted site the address is the truth, so a solver who navigates
   from puzzle A's page to puzzle B's in the same tab sees B.
4. Otherwise "not a puzzle" — and, when the match was **ambiguous**, a one-line offer "Which puzzle is this page?" that
   opens the 1.4 picker.

On sites **not** granted, behaviour is exactly 1.4.1's.

Overrides live in session storage keyed by tab id + normalised URL, dropped when the tab closes; they never write to the
server (except the log, §6).

### 4. Getting and refreshing the key table

- Fetched once the dashboard origin is set and the user is logged in; cached in session storage.
- Refreshed for a hunt on that hunt's `board` websocket event (the extension already receives `{type:"board", uid}`
  and calls `boardChanged(uid)`), debounced (a burst of board events → one fetch, e.g. 5 s).
- Refreshed in full after a grant, on worker start, and on dashboard origin change (old table dropped immediately).
- A version-gated server: a dashboard without `/api/page-keys` (404/405) means "no key matching" — 1.4.1 behaviour,
  no error shown.

### 5. Asking for the site grant

`chrome.permissions.request({ origins: ["https://*.<site>/*"] })` (covers `www.` and the bare host; one request per
hunt site). It must run inside a user click in an extension page (panel or Options). Offered at three moments, all as a
panel/Options button, never as an unprompted browser dialog:

- **The dashboard opens a puzzle page** (Open puzzle / Puzzle page link → `openPage`): the extension knows the URL; if
  its host is a hunt site and not granted, the panel shows "Show chat on every <site> page? [Allow] [Not now]".
- **A press** (toolbar / shortcut / right-click) on a page whose host is an ungranted hunt site: same banner above the
  picker.
- **Options**: a "Hunt sites" list of the active hunts' sites with Allow / Remove per site, and which are granted.

"Not now" hides the banner for that site for the session. A refused or revoked grant is just "not granted".
On grant: refresh the key table and re-run `refreshTab` on the active tab.

### 6. Correcting a match + the log

When the panel shows a chat on a granted page (key match or override), a small "Not this puzzle?" link opens the picker
for this page. Each puzzle row offers two actions (wording is the builder's within this meaning):

- **"Show its chat here"** (default, primary): sets the per-page override (§3.1). No URL write.
- **"Make this its page"**: the 1.4 link write (`POST /api/puzzles/<id>/link` with `expected_url`), unchanged.

Every correction — and every picker use on a granted site where the key match was `none` or `ambiguous` — is logged:
new route `POST /api/page-feedback` with `{page_url, title, hunt_uid, matched: {kind, puzzle_id?, group_id?, key?},
chosen_puzzle_id, action: "show_here" | "make_page"}` → the existing web audit log (`_audit`, `bot/web/actions.py`) with
action `"page_match_feedback"` and the JSON as `detail`. Best-effort: a failed log never blocks the correction. Gated
like `page-match`. (No migration: `_audit` stores free-form detail.)

### 7. Close solved

Today Close solved closes sheet tabs of solved puzzles and the hunt pages the extension remembered. Add: for each
**granted** hunt site, `chrome.tabs.query({ url: "https://*.<site>/*" })` (with host access the URLs are readable and
the filter works); a tab whose key match (§2) is a **solved puzzle** (not a group, not ambiguous, not none) is closed,
under all of today's rules (a window is never left empty; never a sheet or the dashboard; not while loading/pending).
Per-page overrides count as a match for their puzzle.

*(Builder-check calls:)*
- **Fresh data first.** Close solved is a click, so it refetches the key table for the hunts involved before deciding
  (one request); a stale `solved` flag or key never closes a tab.
- **A remembered page tab on a granted site** closes only if its current address key-matches the solved puzzle (or has
  a per-page override for it) **or** it is still on the exact URL it was opened with. If it now matches another puzzle,
  is ambiguous, or matches nothing, it stays open. On sites **not** granted, today's rule is unchanged (closed wherever
  it has navigated, as its address can't be read).

### 8. Privacy and store copy

- Privacy page: after a solver allows a hunt site, the extension reads the addresses of tabs on that site to show the
  matching puzzle's chat and to close solved puzzles' pages; the matching happens in the browser; an address is sent to
  the dashboard only when the solver corrects a match or uses the picker (and is then logged). Sites can be removed in
  Options or the browser's extension settings. The extension never reads page content.
- Store listing / reviewer notes / AMO notes: the same, plus that `optional_host_permissions` is requested per hunt
  site from a button, never at install.

## Constraints

- No new install-time permission; manifest permissions unchanged (only `version` → `1.5.0`). Firefox uses the same
  optional host request (`permissions.request` from a click in the sidebar/options).
- Both stores: no remote code; key table is data.
- The tokeniser is one rule, pinned by shared test vectors run on both the Python and JS side.
- `versions.json` latest moves to 1.5.0 only after the Chrome Store publishes it.
- Ship the server (staging → main) before the store release; a 1.5.0 extension against an older dashboard degrades to
  1.4.1 behaviour.

## Left to the builder

Exact JSON shape of a group's `chat`, debounce interval, Options layout, banner/link copy within the meanings above,
where the override map lives in background.js, test placement.
