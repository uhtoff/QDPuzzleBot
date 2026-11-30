# Set a Puzzle's URL from Its Page — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From a hunt's puzzle page, a solver links the page to a puzzle in one or two clicks (toolbar button, right-click, shortcut); a hand-set link then reaches the other teams on the same multi-team hunt.

**Architecture:** The server decides: a new `GET /api/page-match` picks the hunt and ranks its puzzles using pure functions in `bot/core/page_match.py` and one shared URL-guess function in `bot/utils/urls.py`. The extension only carries the page URL from a user gesture (`activeTab`) to the side panel, which shows the picker and writes through the existing `POST /api/puzzles/<id>/link`. Cross-team sharing lives in `PuzzleService` (push after a set, pull at create).

**Tech Stack:** Python 3.12, Quart, discord.py, MySQL/MariaDB (pytest, mocked DAOs); MV3 extension, plain ES modules (vitest).

**Spec:** `docs/superpowers/specs/2026-11-30-set-puzzle-url-from-page-design.md` — read it first; this plan argues from it.

## Global Constraints

- Branch off local `staging` in a worktree; copy gitignored `config.json` + `google_secrets.json` from the main checkout before running pytest.
- Python tests: `timeout 180 pipenv run python -m pytest <files> -q > /tmp/t.log 2>&1`. Extension tests: `cd extension && timeout 120 npx vitest run <files> > /tmp/v.log 2>&1`.
- Before any push: `pipenv run ruff check` and `pipenv run basedpyright bot/` (0 errors; CI gates on it).
- No migration. No new install-warning permission: manifest gains only `activeTab`, `contextMenus`, `commands`.
- Chrome minimum stays 116; Firefox minimum stays 140.
- `sidePanel.open()` / `sidebarAction.open()` must be called synchronously inside the gesture handler — no `await` before it.
- Exact copy: unrecognised-tab notice `This page isn't linked to a puzzle. Press the toolbar button to link it.`; menu item `This is the page for…`; replace confirm `Puzzle {name} already links to {url}. Replace it?`; relink offer `Link this page to a different puzzle`; no-sheet success `Linked`; hunt chooser heading `Which hunt is this page for?`.
- Extension version stays `1.3.1` in this plan (Russ decides 1.3.1 vs 1.4.0 at release).
- Cross-team sharing never overwrites a hand-set URL and never crosses outside one `multi_team_hunts` row.
- Dashboard UI copy says "link"/"URL"; don't introduce new jargon.

## Review Focus

1. **Page URL with query/fragment/`www.`/trailing slash vs a stored guess** — `url_is_guess` must still say True (Task 1 test `test_url_is_guess_ignores_noise`).
2. **Same hunt URL visible on two team servers** (hub admin) — detection returns no hunt and lists the tied hunts first; never auto-picks (Task 2 `test_detect_tie_is_no_match`, Task 3 `test_route_tie_lists_tied_first`).
3. **Panel not yet connected when the toolbar press opens it** — the press must not be lost; the pending request is delivered when the panel connects (Task 8 `deliversPendingOnConnect`).
4. **Two teams set the same puzzle at once** — sharing takes one sibling lock at a time, after the caller's lock is released, so no lock cycle (Task 4 `test_share_runs_outside_caller_lock`).
5. **Non-http(s) page** (`chrome://`, `about:`, `file:`, extension pages, the PDF viewer's internal URL) — route returns 400 `bad_url`; panel shows the unrecognised notice instead of a picker (Task 3 `test_route_rejects_non_http`, Task 9 `badUrlShowsNotice`).

---

### Task 1: One shared URL-guess function

**Files:**
- Modify: `bot/utils/urls.py`
- Modify: `bot/core/puzzle_service.py` (`create_puzzle`, the `if hunt.url:` block ~4633)
- Test: `tests/test_puzzle_url_guess.py`

**Interfaces:**
- Produces:
  - `guess_puzzle_url(hunt_url: str | None, puzzle_prefix: str | None, url_sep: str | None, name: str) -> str` — `""` when `hunt_url` is blank; else exactly today's `f"{normalize_external_url(hunt_url).rstrip('/')}/{puzzle_prefix or 'puzzle'}/{puzzle_url_slug(name, sep=url_sep)}"` (pass `url_sep` through unchanged, as today).
  - `comparable_url(url: str | None) -> str` — lowercase scheme-less host without leading `www.`, path without trailing `/`, query and fragment dropped; `""` for blank.
  - `url_is_guess(stored_url: str | None, hunt_url, puzzle_prefix, url_sep, name) -> bool` — True if `comparable_url(stored_url) == ""` or equals `comparable_url(guess_puzzle_url(...))`.

- [ ] **Step 1: Write the failing tests**

```python
from bot.utils.urls import guess_puzzle_url, comparable_url, url_is_guess

def test_guess_matches_create_puzzle_format():
    assert guess_puzzle_url("hunt.example.com/", "puzzles", "_", "Crème Brûlée") == \
        "https://hunt.example.com/puzzles/creme_brulee"
    assert guess_puzzle_url("https://h.org", None, "-", "A B") == "https://h.org/puzzle/a-b"
    assert guess_puzzle_url("", "p", "-", "A") == ""

def test_url_is_guess_ignores_noise():
    assert url_is_guess("http://www.h.org/puzzle/a-b/?x=1#top", "https://h.org", None, "-", "A B")
    assert url_is_guess("", "https://h.org", None, "-", "A B")
    assert url_is_guess(None, "https://h.org", None, "-", "A B")
    assert not url_is_guess("https://h.org/puzzles/31007/view", "https://h.org", None, "-", "A B")

def test_comparable_url_keeps_path_case_insensitive_host():
    assert comparable_url("HTTPS://WWW.H.org/X/") == "h.org/X"
```

Plus a create-path regression: extend `tests/test_create_service.py` with `test_create_puzzle_url_uses_shared_guess` asserting the created puzzle's `url` equals `guess_puzzle_url(hunt.url, hunt.puzzle_prefix, hunt.url_sep, name)` for a hunt with `puzzle_prefix="puzzles"`, `url_sep="_"`.

- [ ] **Step 2: Run, expect ImportError FAIL.**
- [ ] **Step 3: Implement the three functions; replace the inline block in `create_puzzle` with `new_puzzle.url = guess_puzzle_url(hunt.url, hunt.puzzle_prefix, hunt.url_sep, name)` guarded by `if hunt.url:`** (Task 5 later changes this line).
- [ ] **Step 4: Run `tests/test_puzzle_url_guess.py tests/test_create_service.py`; expect PASS.**
- [ ] **Step 5: Commit** `refactor(urls): one shared puzzle URL guess (create_puzzle uses it)`.

---

### Task 2: Page matching — pure functions

**Files:**
- Create: `bot/core/page_match.py`
- Test: `tests/test_page_match.py`

**Interfaces:**
- Consumes: `comparable_url`, `url_is_guess` (Task 1).
- Produces:
  - `SHARED_HOSTS: frozenset[str]` — at least `docs.google.com`, `drive.google.com`, `sheets.google.com`, `dropbox.com`, `dl.dropboxusercontent.com`, `youtube.com`, `youtu.be`, `github.com`, `imgur.com`, `i.imgur.com`, `discord.com`, `cdn.discordapp.com`.
  - `host_of(url: str) -> str` — host from `comparable_url`.
  - `@dataclass(frozen=True) class HuntCandidate: uid: str; name: str; url: str; sites: frozenset[str]`
  - `hunt_sites(hunt_url: str, hand_set_urls: Iterable[str]) -> frozenset[str]` — host of hunt URL + hosts of hand-set URLs, minus `SHARED_HOSTS`.
  - `detect_hunt(page_url: str, hunts: list[HuntCandidate], hint_uid: str | None) -> tuple[HuntCandidate | None, list[HuntCandidate]]` — returns (chosen, tied). Rule 1: among hunts whose hunt-URL *directory* (`comparable_url` up to and including the last `/` of the path; a path with no `.` in its last segment is itself a directory) prefixes `comparable_url(page_url) + "/"` (path-boundary safe), take the longest; if 2+ share the longest → `(None, those)`. Rule 2: hunts whose `sites` contain the page host (host not in `SHARED_HOSTS`): exactly one → it; 2+ → `(None, those)`. Rule 3: `hint_uid` matching a hunt → it. Else `(None, [])`. A tie from rule 1 or 2 still lets rule 3 pick **only if the hint is among the tied**.
  - `@dataclass class RankedPuzzle: id: int; name: str; url: str; url_is_guess: bool; solved: bool; sheet_url: str | None; score: float`
  - `rank_puzzles(puzzles: list[dict], hunt: dict, title: str, page_url: str) -> list[RankedPuzzle]` — `puzzles` are `data.get_hunt_puzzles` dicts; `hunt` has `url`, `puzzle_prefix`, `url_sep`. Sort key: `(not url_is_guess, -score, solved, name.casefold())`. `score` = token Jaccard between name tokens and tokens of `title` + last path segment of `page_url` (tokens: lowercase `[a-z0-9]+` after `unicodedata` NFKD accent strip; drop tokens of length < 2).

- [ ] **Step 1: Write the failing tests** (two-instance cases so a wrong sort or swap disagrees):

```python
def test_detect_longest_prefix_wins():  # PB island10 vs a hunt at the site root
    root = HuntCandidate("R", "Root", "https://www.pb.com/", frozenset({"pb.com"}))
    isl = HuntCandidate("I", "Isl", "https://pb.com/island10/index.php", frozenset({"pb.com"}))
    assert detect_hunt("https://pb.com/island10/index.php?f=showPuzzle&id=RMPLV", [root, isl], None)[0] is isl

def test_detect_unique_host_outside_hunt_path():  # CMU
    cmu = HuntCandidate("C", "CMU", "https://cmu.ex/hunt/current/view/", frozenset({"cmu.ex"}))
    other = HuntCandidate("O", "O", "https://o.ex/", frozenset({"o.ex"}))
    assert detect_hunt("https://cmu.ex/puzzle/31007/view/", [cmu, other], None)[0] is cmu

def test_detect_tie_is_no_match():
    a = HuntCandidate("A", "Team A", "https://h.ex/", frozenset({"h.ex"}))
    b = HuntCandidate("B", "Team B", "https://h.ex/", frozenset({"h.ex"}))
    chosen, tied = detect_hunt("https://h.ex/puzzle/x", [a, b], None)
    assert chosen is None and {t.uid for t in tied} == {"A", "B"}
    assert detect_hunt("https://h.ex/puzzle/x", [a, b], "B")[0] is b   # hint among tied

def test_shared_hosts_never_match():
    a = HuntCandidate("A", "A", "https://h.ex/", hunt_sites("https://h.ex/", ["https://docs.google.com/x"]))
    assert "docs.google.com" not in a.sites
    assert detect_hunt("https://docs.google.com/document/d/1", [a], None) == (None, [])

def test_hint_used_when_nothing_matches():
    a = HuntCandidate("A", "A", "https://h.ex/", frozenset({"h.ex"}))
    assert detect_hunt("https://elsewhere.ex/p", [a], "A")[0] is a

def test_rank_guess_first_then_title_match():
    hunt = {"url": "https://h.ex", "puzzle_prefix": None, "url_sep": "-"}
    ps = [
        {"id": 1, "name": "Flight Risks", "url": "https://h.ex/x/flight", "solved": False, "sheet_url": "s1"},
        {"id": 2, "name": "Alpha", "url": "https://h.ex/puzzle/alpha", "solved": False, "sheet_url": "s2"},
        {"id": 3, "name": "Flight Plan", "url": "", "solved": False, "sheet_url": "s3"},
        {"id": 4, "name": "Zed", "url": "https://h.ex/puzzle/zed", "solved": True, "sheet_url": "s4"},
    ]
    ids = [p.id for p in rank_puzzles(ps, hunt, "Flight Plan - Puzzle Boat", "https://h.ex/p?id=Q")]
    assert ids[:3] == [3, 2, 4] and ids[3] == 1   # guesses first (title best, then unsolved, then solved), hand-set last
```

- [ ] **Step 2: Run, expect FAIL (module missing).**
- [ ] **Step 3: Implement `bot/core/page_match.py` per the Interfaces block.** No DB, no Quart imports.
- [ ] **Step 4: Run; expect PASS.**
- [ ] **Step 5: Commit** `feat(page-match): pick a page's hunt and rank its puzzles`.

---

### Task 3: `GET /api/page-match`

**Files:**
- Modify: `bot/web/data.py` — add `url_sep, puzzle_prefix` to `get_all_hunts` SELECT; add `async def get_puzzle_urls_for_hunts(hunt_ids: list[int]) -> list[dict]` (`SELECT hunt_id, name, url FROM puzzles WHERE hunt_id IN (...) AND parent_puzzle_id IS NULL AND url IS NOT NULL AND url != ''`; `[]` for empty input).
- Modify: `bot/web/api.py` — new route.
- Test: `tests/test_page_match_route.py` (mirror `tests/test_create_hunt_input.py`'s `make_web_app("api")` + patched `bot.web.auth.session` pattern; patch `bot.web.api.resolve_membership`, `bot.web.api.hunt_visible`, `bot.web.api.data.*`).

**Interfaces:**
- Consumes: Task 1 `url_is_guess`; Task 2 `HuntCandidate`, `hunt_sites`, `detect_hunt`, `rank_puzzles`.
- Produces: `GET /api/page-match?url=<page>&title=<t>&hunt_uid=<explicit>&hint_uid=<hint>`, `@login_required`. Response 200:
  `{"hunt": {"uid","name"} | null, "candidates": [{"uid","name"}], "puzzles": [{"id","name","url","url_is_guess","solved","sheet_url"}]}`.
  - Hunts considered: visible (same check as `list_hunts`) and not archived.
  - `hunt_uid` given: use it (404 `not_found` if not among those hunts), skip detection.
  - Else `detect_hunt(url, candidates, hint_uid)`; sites built from each hunt's hand-set URLs only (`not url_is_guess(row.url, hunt…, row.name)`).
  - `candidates`: tied hunts first (detection order), then the remaining active visible hunts by name. `puzzles`: `rank_puzzles(get_hunt_puzzles(hunt, guild_snowflake), …)` when a hunt is chosen, else `[]`.
  - 400 `{"error":"bad_url"}` when `url` is missing or its scheme isn't http/https.

- [ ] **Step 1: Write failing tests:** `test_route_picks_hunt_and_ranks` (two visible hunts, one matches by prefix; asserts `hunt.uid`, puzzle order ids, `url_is_guess` flags), `test_route_tie_lists_tied_first` (two hunts same URL + a third unrelated; `hunt` null, `candidates` uids == [A, B, C] with A/B in either order first), `test_route_explicit_hunt_uid_skips_detection`, `test_route_ignores_archived_and_invisible`, `test_route_rejects_non_http` (`chrome://extensions` → 400 `bad_url`), `test_route_sites_ignore_guessed_urls` (hunt A's only off-host URL is a guess on its own host → a page on `other.ex` gives no match).
- [ ] **Step 2: Run, expect 404/FAIL.**
- [ ] **Step 3: Implement the route and data helpers.**
- [ ] **Step 4: Run the new file + `tests/test_page_match.py`; expect PASS.**
- [ ] **Step 5: Commit** `feat(api): /api/page-match — which hunt a page is for, puzzles ranked`.

---

### Task 4: Share a hand-set URL with the other teams (push)

**Files:**
- Modify: `bot/store/mysqldb.py` — `MySQLPuzzleJsonDb.find_top_level_by_name(hunt_id: int, name: str) -> PuzzleData | None` (`WHERE hunt_id=%s AND name=%s AND parent_puzzle_id IS NULL ORDER BY id LIMIT 1`; collation does case/accent).
- Modify: `bot/core/puzzle_service.py` — new `async def share_url_with_teams(self, puzzle: PuzzleData) -> list[tuple[HuntData, PuzzleData]]`.
- Modify: `bot/web/actions.py` `set_puzzle_link` — after the `async with puzzle_lock(...)` block, `shared = await cog.service.share_url_with_teams(puzzle)` and audit each pair (see Produces).
- Modify: `bot/cogs/puzzles.py` `link` — `await after_puzzle_unlock(lambda: self.service.share_url_with_teams(puzzle))` after `set_puzzle_url`.
- Test: `tests/test_share_url_with_teams.py`

**Interfaces:**
- Consumes: Task 1 `url_is_guess`; `MultiTeamDb.for_hunt`, `MultiTeamDb.members`; `voice._guild_for_hunt(bot, hunt)`; `self.notifier.refresh_info(guild, hunt, puzzle)`; `self._gsheet_cog(hunt).update_puzzle(p)`.
- Produces: `share_url_with_teams(puzzle)` — returns the (hunt, sibling) pairs it updated. Behaviour: no-op (`[]`) if `puzzle.url` is blank or a guess for its own hunt, or the hunt has no multi-team row. For each member hunt ≠ own, not archived: sibling = `find_top_level_by_name`; skip if none or its URL is not a guess for *its* hunt; else take `puzzle_lock(sibling.id)` (one at a time, never nested), re-read, re-check, set `url`, commit, update its sheet, refresh pinned info (guild via `_guild_for_hunt`; skip refresh if None), `logger.info("shared URL from puzzle %s to puzzle %s", ...)`. Audit: `_audit` needs the web user, so the **web route** writes one `_audit("link_shared", puzzle_id=sibling.id, hunt_uid=sibling_hunt.uid, detail=f"from puzzle {puzzle.id}")` per returned pair; `!link` relies on the INFO log. Never raises: each sibling in its own `try/except Exception: logger.exception(...)`.

- [ ] **Step 1: Write failing tests:** `test_share_fills_guess_sibling` (A hand-set → B guess gets it, sheet updated, pin refreshed), `test_share_never_overwrites_hand_set`, `test_share_noop_when_source_is_guess`, `test_share_skips_archived_and_non_members` (a hunt with the same name outside the multi-team row is untouched — assert `find_top_level_by_name` never called with its id), `test_share_one_sibling_failure_does_not_stop_others`, `test_share_runs_outside_caller_lock` (web route: assert `share_url_with_teams` awaited after `puzzle_lock` exited — patch `bot.web.actions.puzzle_lock` with a context manager recording enter/exit order), `test_bang_link_shares_after_unlock` (cog `link` hands the call to `after_puzzle_unlock`).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run new file + `tests/test_link*` if present; expect PASS.**
- [ ] **Step 5: Commit** `feat(teams): a hand-set puzzle URL reaches the other teams' guessed copies`.

---

### Task 5: Use another team's hand-set URL at create (pull)

**Files:**
- Modify: `bot/core/puzzle_service.py` — `create_puzzle` URL line from Task 1; new `def _shared_url_for(self, hunt: HuntData, name: str) -> str | None`.
- Test: `tests/test_share_url_with_teams.py` (same file)

**Interfaces:**
- Consumes: Task 4 `find_top_level_by_name`; `MultiTeamDb.for_hunt/members`; Task 1 `url_is_guess`.
- Produces: `_shared_url_for(hunt, name)` — first (lowest hunt id) other non-archived member hunt's same-name puzzle whose URL is hand-set for *its* hunt; else None. `create_puzzle`: `new_puzzle.url = self._shared_url_for(hunt, name) or guess_puzzle_url(...)` (shared URL used even when `hunt.url` is blank).

- [ ] **Step 1: Failing tests:** `test_create_uses_other_teams_hand_set_url`, `test_create_ignores_other_teams_guess` (falls back to own guess), `test_create_without_multi_team_uses_guess` (MultiTeamDb.for_hunt → None; `find_top_level_by_name` not called).
- [ ] **Step 2: Run, expect FAIL.** — [ ] **Step 3: Implement.** — [ ] **Step 4: Run with `tests/test_create_service.py`; PASS.**
- [ ] **Step 5: Commit** `feat(teams): a new puzzle takes another team's hand-set URL instead of the guess`.

---

### Task 6: Manifest — permissions, menu, shortcut

**Files:**
- Modify: `extension/manifest.json` — `permissions` += `"activeTab"`, `"contextMenus"`; add `"commands": {"link-page": {"suggested_key": {"default": "Alt+Shift+L"}, "description": "Link this page to a puzzle"}}`. (Check `Alt+Shift+L` isn't a Chrome/Firefox default; if it is, pick another Alt+Shift letter and note it.)
- Modify: `extension/scripts/firefoxManifest.js` only if the test shows `contextMenus` needs mapping (Firefox accepts `contextMenus` as an alias of `menus` — keep as is unless `web-ext lint` complains).
- Modify: `extension/store/listing.md`, `extension/store/reviewer-notes.md`, `extension/store/amo-notes.md` — one line each justifying `activeTab`, `contextMenus`, `commands`.
- Test: `extension/test/firefoxManifest.test.js`

- [ ] **Step 1: Failing test** `keepsLinkPagePermissions`: derived Firefox manifest has `activeTab` and `contextMenus` in `permissions` and `commands["link-page"]` intact.
- [ ] **Step 2: Run, FAIL. Step 3: edit manifest + store docs. Step 4: run test + `npm run lint:firefox` after `./package.sh` if that's how dist is built (read `package.sh`); PASS.**
- [ ] **Step 5: Commit** `feat(extension): activeTab, right-click menu and shortcut for linking a page`.

---

### Task 7: Toolbar button opens the panel and reports the press

**Files:**
- Modify: `extension/src/lib/panelHost.js`
- Test: `extension/test/panelHost.test.js`

**Interfaces:**
- Produces: `createPanelHost({ sidePanel, sidebarAction, action, path, onAction })` — `onAction(tab)` called on every toolbar press.
  - Chrome: `setup()` calls `setPanelBehavior({ openPanelOnActionClick: false })`, `setOptions(...)`, and registers once `action.onClicked(tab => { sidePanel.open({ windowId: tab.windowId }); onAction(tab); })` — `open` first, synchronously.
  - Firefox: `action.onClicked(tab => { sidebarAction.open(); onAction(tab); })` — `open()`, not `toggle()`.
  - `open(windowId)` unchanged.
  - Exported `openFromGesture(windowId)` on the host: Chrome `sidePanel.open({windowId})`, Firefox `sidebarAction.open()` — used by menu/command handlers (Task 8).
- Update existing panelHost tests that asserted `openPanelOnActionClick: true` / `toggle()`: same falsifying power, new expectation (the contract changed per spec "Entry points 1").

- [ ] **Step 1: Failing tests:** `chromeOpensThenReports` (open called before onAction, with the tab's windowId; behaviour set false), `firefoxOpensNotToggles`, `listenerRegisteredOnce` (setup twice → one press → one open, one onAction), `openFromGestureBothBrowsers`.
- [ ] **Steps 2–4: run FAIL → implement → PASS.**
- [ ] **Step 5: Commit** `feat(extension): toolbar opens the panel and reports the press (no more toggle)`.

---

### Task 8: Background — route a press to the panel

**Files:**
- Create: `extension/src/lib/linkRequest.js`
- Modify: `extension/src/background.js` (panel host creation with `onAction`; `chrome.commands.onCommand`; `chrome.contextMenus.create` in install/startup setup + `onClicked`; port `get` handler; new panel message `linked`)
- Test: `extension/test/linkRequest.test.js`

**Interfaces:**
- Produces (pure, in `linkRequest.js`):
  - `classifyPress({ url, isSheet, isBoard, pageTab }) -> "picker" | "relink" | "none"` — sheet or dashboard board → `"none"`; `pageTab` set → `"relink"`; else `"picker"` (including unreadable/blank url — the panel shows the notice when the route says `bad_url`).
  - `createLinkRequests()` → `{ put(windowId, req), take(windowId) -> req | null }` — one pending request per window, latest wins.
  - Request shape: `{ kind: "picker"|"relink", tabId, windowId, url, title, linkUrl: string|null, hintUid: string|null }`.
- Background wiring:
  - Toolbar (`onAction(tab)`), command `link-page` (`chrome.commands.onCommand(cmd, tab)`), and menu `link-page` (`contexts: ["page","link"]`, title `This is the page for…`, `onClicked(info, tab)`): call `panelHost.openFromGesture(tab.windowId)` first (menu/command only; toolbar already opened), then build the request. Menu on a link: `linkUrl = info.linkUrl`, `title = info.selectionText || tab.title`. `hintUid` = the hunt uid of the window's panel (`portHunt`), else null. `classifyPress` uses `parseSheetUrl`, `parseHuntBoardUrl`, `pageTabs.get(tab.id)`; `"none"` → nothing.
  - If a panel port exists for `windowId`, post `{ type: "link", ...req }`; else `put` it. On the port's `get` message, `take(windowId)` and post it after the normal snapshot.
  - Panel → background `{ type: "linked", tabId, windowId, sheetUrl: string|null, openUrl: string|null }`: if `openUrl`, create a tab beside `tabId` (`index + 1`, `openerTabId`, active) and, when `sheetUrl` parses, `pageTabs.add(newTab.id, sheet)`; when `sheetUrl` parses, also `pageTabs.add(tabId, sheet)`; `persist()`; `refreshTab` the active one.

- [ ] **Step 1: Failing tests (pure):** `sheetAndBoardDoNothing`, `rememberedPageOffersRelink`, `unknownGivesPicker`, `latestPendingWins`, `deliversPendingOnConnect` (put → take returns it once, then null), `perWindowIsolation`.
- [ ] **Steps 2–4: FAIL → implement lib + wiring → PASS** (run whole `extension/test/` once to catch harness stubs missing `contextMenus`/`commands`; add them to the shared chrome stub if a `beforeAll` now throws — an unexpected skip count is a failure).
- [ ] **Step 5: Commit** `feat(extension): a toolbar press, shortcut or right-click hands the page to the panel`.

---

### Task 9: Panel — the picker

**Files:**
- Create: `extension/src/lib/linkPicker.js`
- Modify: `extension/src/panel.js`, `extension/src/panel.html` (a `<section id="picker" hidden>`), `extension/src/panel.css`
- Test: `extension/test/linkPicker.test.js`

**Interfaces:**
- Consumes: Task 3 route; existing `POST /api/puzzles/<id>/link` body `{url}`; Task 8 `link` / `linked` messages.
- Produces (pure, `linkPicker.js`):
  - `pageMatchPath({ url, title, huntUid, hintUid }) -> string` (`/api/page-match?…`, encoded; omits empty params).
  - `filterPuzzles(puzzles, query) -> puzzles` — case/accent-insensitive substring on name; order preserved.
  - `needsConfirm(puzzle) -> boolean` — `!puzzle.url_is_guess`.
  - `pickerView(res) -> { mode: "list"|"choose_hunt"|"notice", ... }` — `res.error === "bad_url"` → notice; `res.hunt` null → `choose_hunt` with `res.candidates`; else `list`.
- Panel behaviour:
  - `not_puzzle` state copy becomes `This page isn't linked to a puzzle. Press the toolbar button to link it.`
  - On `{type:"link"}`: `kind:"relink"` → show a `Link this page to a different puzzle` button that opens the picker; `"picker"` → fetch `pageMatchPath({url: linkUrl ?? url, title, hintUid})`, render per `pickerView`. Header shows hunt name with a "Change" link (re-fetch with `huntUid`). Filter box on top. Rows: name, `✓` when solved, muted "set" tag when `!url_is_guess`.
  - Pick: `needsConfirm` → `confirm(\`Puzzle ${name} already links to ${url}. Replace it?\`)`; then `apiSend("/api/puzzles/"+id+"/link","POST",{url: linkUrl ?? url})`. On ok: post `linked` `{tabId, windowId, sheetUrl: puzzle.sheet_url, openUrl: linkUrl}`; no `sheet_url` → show `Linked`. On `authRequired`/error → existing notice copy.
  - Escape/close button hides the picker and returns to the previous state.

- [ ] **Step 1: Failing tests:** `pathEncodesAndOmitsEmpty`, `filterAccentInsensitiveKeepsOrder` (two matches stay in input order), `confirmOnlyForHandSet`, `badUrlShowsNotice`, `nullHuntChoosesHunt`.
- [ ] **Steps 2–4: FAIL → implement → PASS; run full `extension/test/`, skipped count unchanged.**
- [ ] **Step 5: Commit** `feat(extension): "This is the page for…" picker in the panel`.

---

### Task 10: Docs, full gates, hand-over checks

**Files:**
- Modify: `docs/PLANS.md` row "Extension: set a puzzle's URL from its page" — mark phase 1 + cross-team sharing built (link spec + plan), keep 1b/2 open.
- Modify: user guide extension section (find it under `frontend/` — see memory "User guide upkeep": build-check from a worktree with symlinked `node_modules`, vitest; add `RENAMED_IDS` only if a heading is renamed) — a short "Link a page to its puzzle" subsection.

- [ ] **Step 1:** `timeout 300 pipenv run python -m pytest tests/ -q -n auto > /tmp/t.log 2>&1` (or the project's parallel form if `-n` unavailable) — PASS; `pipenv run ruff check` clean; `pipenv run basedpyright bot/` 0 errors; `cd extension && npx vitest run` PASS with unchanged skip count.
- [ ] **Step 2:** Build test zips with `extension/package.sh`; hand Russ this checklist (he tests on stetson/fedora): (a) Chrome: press toolbar with panel open on a hunt page → picker (proves `activeTab` with panel open); (b) right-click a PDF link on a Puzzle Boat showPuzzle page → PDF opens beside, chat on both; (c) right-click inside Chrome's and Firefox's PDF viewer — note whether the item appears; (d) Alt+Shift+L on a PDF tab; (e) replace-confirm on a hand-set puzzle; (f) Firefox: toolbar opens the sidebar, X closes it; (g) two-team test hunt: set on team A → team B's guessed puzzle updates; create on B after A set → B gets A's URL.
- [ ] **Step 3: Commit** `docs: set-URL-from-page built (phase 1 + cross-team sharing)`.
