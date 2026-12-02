# Extension 1.4.1 Review Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 13 confirmed review findings in the tab-folding, link-a-page picker, URL sharing and privacy disclosure, and package the result as Puzzle Chat 1.4.1 for store submission.

**Architecture:** Each fix lands at the seam the review identified. Tab folding changes in `tabUpdate.js` and `stillTarget` (background.js). Picker logic that can be tested is pulled into pure helpers in `linkPicker.js` / `linkRequest.js` / `closeSolved.js`, and `panel.js` / `background.js` call them. Server fixes are in `_share_url_with_teams`, `set_puzzle_link` and the `page-match` route.

**Tech Stack:** MV3 extension (plain ES modules, vitest), Quart + discord.py (pytest, asyncio_mode=auto), React/Mantine frontend (tsc + vite).

**Spec:** `docs/superpowers/specs/2026-12-01-extension-1-4-1-review-fixes-design.md`

## Global Constraints

- Work in a worktree off **local `staging`** (origin is intentionally behind). Copy `config.json` and `google_secrets.json` from the main checkout into the worktree before running pytest (else conftest dies with exit 4). For the frontend, symlink `frontend/node_modules` from the main checkout.
- No new permissions, no migrations, no new features.
- Sheets' own URL rewrite (`#gid=0` → `?gid=0#gid=0`) on a new tab must still fold (existing tests stay green).
- `frontend/public/extension/versions.json` stays at `"latest": "1.3.0"`.
- Version string is exactly `1.4.1` in `extension/manifest.json`.
- Commands (each wrapped in `timeout`, output to a file):
  - extension: `cd extension && timeout 120 npx vitest run <file> > /tmp/ext.log 2>&1`
  - python: `timeout 180 pipenv run python -m pytest <file> -q > /tmp/test.log 2>&1`
  - types: `timeout 300 pipenv run basedpyright bot/ > /tmp/pyright.log 2>&1` (must report 0 errors)
  - lint: `pipenv run ruff check`
  - frontend: `cd frontend && timeout 300 npm run build > /tmp/fe.log 2>&1`
- Where a pre-existing test's expectation changes, the commit message states what changed in the contract and why (two such tests are named below).

## Review Focus

1. A tab whose first page was the dashboard (Help, board) and that the user then navigates to an open sheet within 30 s must stay open, while a new tab whose first page is a sheet still folds after Sheets' rewrite. Pinned in Task 1.
2. Another solver stored the **same** URL the picker is about to write: no conflict prompt, the write succeeds. Pinned in Task 4 (`test_link_expected_url_mismatch_but_same_new_url_succeeds`).
3. Unpacked 1.4.0 test copies still call `GET /api/page-match?url=…`: it must keep working. Pinned in Task 5 (existing GET tests stay green).
4. The 1.4.1 extension pointed at a dashboard without the POST route (live before deploy) answers 405: the picker shows "This dashboard doesn't support linking pages yet.", not an error. Pinned in Task 6.
5. Two teams playing the same hunt on one hub server: chooser labels must still differ (role name fallback). Pinned in Task 5.

---

### Task 1: A new tab folds only into the spreadsheet its first page was

**Files:**
- Modify: `extension/src/lib/tabUpdate.js` (candidates map ~25-38, fold check ~46)
- Test: `extension/test/tabUpdate.test.js`, `extension/test/backgroundFold.test.js`

**Interfaces:**
- Produces: no new exports. `candidates` becomes `Map<tabId, { at: number, spreadsheetId: string | null }>`, where `spreadsheetId` is `parseSheetUrl(info.url)?.spreadsheetId ?? null` (import `parseSheetUrl` from `./sheetUrl.js`).

- [ ] **Step 1: Write the failing tests**

In `backgroundFold.test.js`, inside the existing `describe`:

```js
it("never folds a tab whose first page was not a sheet, even within 30 s", async () => {
  const ref = fake.existing(rewritten(HUNT_SS, 5));
  fake.existing("https://example.com/");
  await start();
  const t = fake.clickLink(`${ORIGIN}/help`);
  await settle();
  fake.navigate(t, sheet(HUNT_SS, 5));
  await settle();
  expect(fake.tabs.has(t)).toBe(true);
  expect(fake.tabs.has(ref)).toBe(true);
  expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
});
```

In `tabUpdate.test.js`, under "the new tab's candidacy", using that file's existing helpers: `"does not fold a new tab whose first page was another spreadsheet"`. First page `sheet(OTHER_SS)`, then a lookup that registers `HUNT_SS`. Expect `queueReuse` not called.

- [ ] **Step 2: Run both files and confirm the new tests fail** (the backgroundFold one with `["remove", <t>]` in the log).

- [ ] **Step 3: Implement.** On the claim, store `{ at: now(), spreadsheetId }`. `isCandidate(tabId, spreadsheetId)` is true only while within `windowMs` **and** the stored `spreadsheetId` is non-null and equal to the tab's newly registered spreadsheet. The fold check passes `registry.get(tabId)?.spreadsheetId`. Update the header comment to say the candidacy is bound to the first page's spreadsheet.

- [ ] **Step 4: Run `tabUpdate.test.js` and `backgroundFold.test.js`. All pass, including "still folds when Sheets' own URL rewrite supersedes the first page's lookup".**

- [ ] **Step 5: Commit** `fix(extension): a new tab folds only into the spreadsheet its first page was`

### Task 2: The kept tab must still be on the spreadsheet when the fold closes anything

**Files:**
- Modify: `extension/src/background.js` (`stillTarget` and `currentSheet` in the `foldDuplicate` api, ~779-790)
- Test: `extension/test/backgroundFold.test.js`

**Interfaces:**
- Consumes: `parseSheetUrl` (already imported in background.js).

- [ ] **Step 1: Write the failing test** in `backgroundFold.test.js`:

```js
it("leaves both tabs alone when the kept tab was navigated away mid-fold", async () => {
  const ref = fake.existing(rewritten(HUNT_SS, 5), { windowId: 2, active: true });
  fake.existing("https://example.org/", { windowId: 2 });
  fake.existing("https://example.com/");
  await start();
  const origUpdate = fake.chrome.tabs.update;
  let moved = false;
  fake.chrome.tabs.update = async (id, props) => {
    if (id === ref && props.active && !moved) {
      moved = true; // the browser reports the new URL before onUpdated is processed
      fake.tabs.get(ref).url = "https://elsewhere.example/";
    }
    return origUpdate(id, props);
  };
  const dup = fake.clickLink(sheet(HUNT_SS, 7), rewritten(HUNT_SS, 7));
  await settle();
  expect(fake.tabs.has(dup)).toBe(true);
  expect(fake.tabs.get(ref).url).toBe("https://elsewhere.example/");
});
```

Add a second case where the kept tab has `pendingUrl: "https://elsewhere.example/"` set at the same point, while `url` is still the sheet. Same expectations.

- [ ] **Step 2: Run and confirm both fail** (the log shows `remove <dup>` and then `update <ref>`).

- [ ] **Step 3: Implement.** In `stillTarget`, use the live tab already fetched (`chrome.tabs.get(id)`). Return false unless `parseSheetUrl(t.url ?? "")?.spreadsheetId === spreadsheetId` and, if `t.pendingUrl` is set, `parseSheetUrl(t.pendingUrl)?.spreadsheetId === spreadsheetId`. Apply the same `pendingUrl` rule to `currentSheet`: return undefined when a pending URL leaves the spreadsheet.

- [ ] **Step 4: Run `backgroundFold.test.js`. All pass.**

- [ ] **Step 5: Commit** `fix(extension): a fold re-checks the kept tab's live URL before closing anything`

### Task 3: URL sharing refuses a mini as the source and finishes a sibling after a Sheets failure

**Files:**
- Modify: `bot/core/puzzle_service.py` (`_share_url_with_teams`, ~3834-3876)
- Test: `tests/test_share_url_with_teams.py`

**Interfaces:**
- Produces: `share_url_with_teams` keeps its contract (returns `(hunt, sibling)` pairs, never raises). It now returns every sibling whose URL was **committed**, even when that sibling's Sheets update failed.

- [ ] **Step 1: Write the failing tests**

```python
async def test_share_noop_when_source_is_a_mini():
    env = Env()
    env.source.parent_puzzle_id = 99
    got = await _share(env)
    assert got == []
    assert env.sib[2].url == "" and env.sib[3].url == ""
    env.pdb.find_top_level_by_name.assert_not_called()


async def test_share_sheets_failure_still_refreshes_and_reports():
    env = Env()
    env.gsheet.update_puzzle.side_effect = [RuntimeError("sheets down"), None]
    got = await _share(env)
    assert [p.id for _h, p in got] == [20, 30]
    assert env.sib[2].url == REAL and env.sib[3].url == REAL
    assert env.notifier.refresh_info.await_count == 2
    assert env.notifier.board_changed.await_count == 2
```

Make sure `make_puzzle` gives the source `parent_puzzle_id = None` by default; set it explicitly in `Env.__init__` if it doesn't.

**Change to a pre-existing test:** `test_share_one_sibling_failure_does_not_stop_others` asserts `[30]`. Under the new contract, a Sheets failure after the commit no longer drops the sibling. Re-point that test at a failure **before** the commit, so it still proves one sibling's failure doesn't stop the others: make `env.pdb.find_top_level_by_name` raise for hunt 2. Keep `== [30]` and `env.sib[3].url == REAL`, and add `env.sib[2].url == ""`. State this in the commit message.

- [ ] **Step 2: Run the file. The two new tests fail.**

- [ ] **Step 3: Implement.**
  - After the re-read: `if puzzle is None or puzzle.parent_puzzle_id is not None: return []`. Fold that into the existing early-return condition.
  - Inside the sibling lock, wrap only `await gsheet_cog.update_puzzle(sibling)` in its own `try/except Exception: logger.exception("Could not update the sheet for shared URL on puzzle %s", sibling.id)`. `refresh_info`, `board_changed` and `shared.append` then always follow the commit.

- [ ] **Step 4: Run `tests/test_share_url_with_teams.py`. All pass.**

- [ ] **Step 5: Commit** `fix(teams): a mini never shares its URL; a committed shared URL always refreshes, notifies and audits`

### Task 4: The link route refuses to overwrite a URL that changed since the picker listed it

**Files:**
- Modify: `bot/web/actions.py` (`set_puzzle_link`, ~912-945)
- Test: `tests/test_share_url_with_teams.py` (next to `test_web_route_shares_after_lock_released`, reusing its patch set). Extract that set into a local helper if two or more new tests need it.

**Interfaces:**
- Produces: `POST /api/puzzles/<id>/link`, body `{url, expected_url?}`. With `expected_url` present, inside `puzzle_lock`:
  - if `(puzzle.url or "") != expected_url` **and** `(puzzle.url or "") != url`, return `409 {"error": "url_changed", "current_url": puzzle.url or ""}` with no write, no audit and no share.
  - if the stored URL already equals `url`, return `{"ok": True}` with no write and no share.
  - Without `expected_url` the behaviour is unchanged (the dashboard path).

- [ ] **Step 1: Write the failing tests**
  - `test_link_expected_url_mismatch_is_409`: stored `OLD`, body `{"url": REAL, "expected_url": ""}` gives 409 with `current_url == OLD`. `set_puzzle_url` and `share_url_with_teams` are not awaited.
  - `test_link_expected_url_mismatch_but_same_new_url_succeeds`: stored `REAL`, body `{"url": REAL, "expected_url": ""}` gives 200. `set_puzzle_url` is not awaited.
  - `test_link_expected_url_match_writes`: stored `OLD`, `expected_url = OLD` gives 200, and `set_puzzle_url` is awaited with `REAL`.

- [ ] **Step 2: Run and confirm the first two fail.**

- [ ] **Step 3: Implement** per the Interfaces block. Read `expected_url` as `body.get("expected_url")`. Only a `str` counts as present; strip it like `url`.

- [ ] **Step 4: Run the file. All pass.**

- [ ] **Step 5: Commit** `fix(web): link route refuses to replace a URL that changed since the picker listed it`

### Task 5: page-match accepts POST and labels each hunt with its team

**Files:**
- Modify: `bot/web/api.py` (`page_match_route`, ~141-200)
- Test: `tests/test_page_match_route.py`

**Interfaces:**
- Produces:
  - `/api/page-match` with `methods=["GET", "POST"]`. POST reads `url`, `title`, `hunt_uid` and `hint_uid` from the JSON body. GET reads them from the query string, as now. One shared body after reading the params.
  - Each `candidates[]` item and `hunt` gains `"team": str | None`. That is the guild name (`guilds_map[h["guild_id"]]["guild_name"]`). When two or more visible candidates share a `guild_id`, it's the hunt's gating role name instead, resolved as in the hunt-detail route (`bot_app().bot.get_guild(int(snowflake))`, then `.get_role(h["role_id"])`), falling back to the guild name when unresolvable.

- [ ] **Step 1: Write the failing tests**
  - `test_route_post_body_matches_get`: the same params via `client.post("/api/page-match", json={...})` give the same JSON as the GET. Patch the CSRF guard the way other POST tests in `tests/` do, or send the header they send.
  - `test_route_labels_team_by_guild_name`: the fixture's `get_guilds_map` returns two guilds with names "Alpha" and "Beta", and the two hunts have the same name on different guilds. Each candidate's `team` is its guild name.
  - `test_route_labels_team_by_role_on_shared_guild`: two hunts on one guild with `role_id`s 7 and 8. Patch `bot.web.api.bot_app` so `get_guild().get_role(7/8)` give names "Red" and "Blue". The teams are "Red" and "Blue".

  The existing fixture patches `get_guilds_map` to `{5: {"guild_snowflake": "123"}}`. Extend `build()` with an optional `guilds=` argument and leave the default unchanged, so the existing GET tests stay as they are (Review Focus 3).

- [ ] **Step 2: Run and confirm the new tests fail** (405 for POST; `team` KeyError).

- [ ] **Step 3: Implement** per Interfaces.

- [ ] **Step 4: Run `tests/test_page_match_route.py`. All pass. Run basedpyright, which reports 0 errors.**

- [ ] **Step 5: Commit** `fix(web): page-match takes the page address in a POST body and labels hunts by team`

### Task 6: The picker binds to its dashboard, sends what it saw, posts page-match and shows teams

**Files:**
- Modify: `extension/src/lib/linkPicker.js`, `extension/src/api.js` (`request`, error return), `extension/src/panel.js` (`loadPicker` ~500, `renderChooser` ~519, `renderPuzzleList` ~536, `doLink` ~596, `reset` branch ~641)
- Test: `extension/test/linkPicker.test.js`

**Interfaces:**
- Consumes: Task 4's 409 `{error: "url_changed", current_url}` and Task 5's POST route and `team` field.
- Produces (`linkPicker.js`):
  - `pageMatchRequest({ url, title, huntUid, hintUid }) -> { path: "/api/page-match", body: { url, title?, hunt_uid?, hint_uid? } }`. Empty values are omitted, as `pageMatchPath` did. It **replaces** `pageMatchPath`.
  - `huntLabel({ name, team }) -> string`: `"Name — Team"` when `team` is a non-empty string, else `name`.
  - `linkConflict(res) -> { currentUrl: string } | null`: non-null only for `res.status === 409 && res.error === "url_changed"`.
  - `pickerLoadNotice(res, huntUid)` also returns the "doesn't support" text for `res.status === 405`.
- `api.js` `request`: the `!res.ok` return also carries `current_url` when the JSON body has it: `{ error, status, current_url }`.

- [ ] **Step 1: Write the failing tests** in `linkPicker.test.js`:
  - `pageMatchRequest` puts `url` in the body, omits empty `title`, `hunt_uid` and `hint_uid`, and always uses path `/api/page-match`. **Change to a pre-existing test:** `pathEncodesAndOmitsEmpty` is re-pointed at `pageMatchRequest` with the same omit-empty assertions, because the address now goes in the body to keep it out of access logs (spec fix 11).
  - `huntLabel({name:"Hunt", team:"Alpha"}) === "Hunt — Alpha"`, `huntLabel({name:"Hunt", team:null}) === "Hunt"`.
  - `linkConflict({status:409, error:"url_changed", current_url:"https://x/"})` gives `{currentUrl:"https://x/"}`. It gives `null` for 409 with another error, and for 404.
  - `pickerLoadNotice({status:405}, null)` gives the "doesn't support" text.

- [ ] **Step 2: Run and confirm they fail.**

- [ ] **Step 3: Implement the helpers and `api.js`.** Then in `panel.js`:
  - `loadPicker` uses `apiSend(r.path, "POST", r.body)` and stores `pickerOrigin = await getOrigin()` before the request.
  - The chooser and list header use `huntLabel`.
  - `doLink`:
    - Abort with `dropLink()` if `await getOrigin() !== pickerOrigin`.
    - Send `{ url, expected_url: p.url ?? "" }`.
    - On `linkConflict(res)`, show the existing inline confirm row, worded "Someone changed this puzzle's link to <currentUrl>. Replace it?" Confirming re-sends with `expected_url: currentUrl`.
  - The `reset` branch calls `dropLink()` and sets `pickerOrigin = null`.

- [ ] **Step 4: Run `linkPicker.test.js` and the whole extension suite (`npx vitest run`). All pass, and the skipped count is unchanged.**

- [ ] **Step 5: Commit** `fix(extension): picker binds to its dashboard, refuses stale overwrites, posts page-match, shows teams`

### Task 7: The picker follows its tab, a sheetless relink drops the old chat, and Close solved closes linked pages

**Files:**
- Modify: `extension/src/lib/linkRequest.js`, `extension/src/lib/closeSolved.js` (`canClose`), `extension/src/background.js` (`get` handler ~926, `linkedPage` ~1149-1176, `canClose` call sites ~1224/1238/1246), `extension/src/panel.js` (`doLink`, plus a `chrome.tabs.onUpdated` listener next to the existing `onActivated` one ~720)
- Test: `extension/test/linkRequest.test.js`, `extension/test/closeSolved.test.js`, `extension/test/backgroundFold.test.js` (sheetless relink)

**Interfaces:**
- Produces (`linkRequest.js`):
  - `linkRequestFits(req, tab) -> boolean`: `!!tab && tab.id === req.tabId && (tab.url ?? "") === req.url`.
  - `dropsLinkOnUpdate(req, tabId, info) -> boolean`: `!!req && tabId === req.tabId && (info.status === "loading" || typeof info.url === "string")`.
- Changes `canClose(item, tab, isBoardUrl = () => false)`. A `"page"` item closes when `tab` exists, `tab.status !== "loading"`, there's no `tab.pendingUrl`, and `tab.url` is empty **or** is neither a sheet (`parseSheetUrl`) nor `isBoardUrl(tab.url)`. The background passes `(u) => parseHuntBoardUrl(u, origin) !== null`.

- [ ] **Step 1: Write the failing tests**
  - `linkRequestFits`: the same tab and URL give true. Another tab, a changed URL, an unreadable (`undefined`) URL and a null tab each give false.
  - `dropsLinkOnUpdate`: `{status:"loading"}` or `{url:"…"}` on the request's tab gives true. `{status:"complete"}`, another tab and a null `req` give false.
  - `canClose` (in `closeSolved.test.js`): a page item with a readable hunt URL (`https://hunt.example/p/1`) and `status:"complete"` is true. One with a sheet URL is false. One with a board URL (via `isBoardUrl`) is false. Loading or `pendingUrl` is false.
  - `backgroundFold.test.js`: `"relinking a page to a sheetless puzzle stops showing the old chat"`. Remember a tab against `FILES_SS` (open it through the harness's linked-page message, or seed `pageTabEntries` in session storage), deliver `{type:"linked", tabId, sheetUrl:null}` on a panel port, settle, and expect the tab's registry entry to be gone. If posting on a port isn't reachable in this harness, put this case in a new focused test of `linkedPage` instead. Say which in the commit.

- [ ] **Step 2: Run and confirm they fail.**

- [ ] **Step 3: Implement.**
  - `get` handler: after `refreshTab`, post `pendingLink` only if `linkRequestFits(pendingLink, tab)`. Otherwise drop it.
  - `linkedPage`: `if (sheet) pageTabs.add(tabId, sheet); else pageTabs.remove(tabId);`, the same for `created.id`, then `persist()` and refresh as now.
  - `panel.js`:
    - `doLink` re-reads `await chrome.tabs.get(req.tabId).catch(() => null)` before sending and calls `dropLink()` unless `linkRequestFits(req, tab)`.
    - Add `chrome.tabs.onUpdated.addListener((tabId, info) => { if (dropsLinkOnUpdate(linkReq, tabId, info)) dropLink(); })`.
  - `canClose` call sites pass the board predicate built from `await getOrigin()`.

- [ ] **Step 4: Run the four test files, then the whole extension suite. All pass, and the skipped count is unchanged.**

- [ ] **Step 5: Commit** `fix(extension): picker follows its tab, sheetless relink drops the old chat, Close solved closes linked pages`

### Task 8: Privacy disclosure, store notes, version 1.4.1 and packaging

**Files:**
- Modify: `frontend/src/pages/Privacy.tsx` (~78-84, 104-110, 122-127, "Last updated" ~27), `extension/store/amo-notes.md:50`, `extension/README.md:61`, `extension/manifest.json` (`"version": "1.4.1"`), plus any store doc that names `1.4.0` as the version being submitted (`grep -rn "1\.4\.0" extension/store extension/README.md`)

- [ ] **Step 1: Privacy page.** Required content (the wording is the implementer's):
  - The extension also reads the address and title of the page you are on, **only** when you press its toolbar button, use its shortcut or choose "Link this page" from the right-click menu (`activeTab`).
  - When the "This is the page for…" picker opens, it sends that address and title to this dashboard to find the hunt and rank its puzzles, before you choose and even if you cancel. Choosing a puzzle saves the address as that puzzle's link.
  - The extension can read a linked page's address while you stay on it, but it has no ongoing access to hunt websites' content.
  - The logs sentence: the page address and title travel in the request body, so they are not in the access logs. The sheet id still is.
  - Set "Last updated" to 1 December 2026.

- [ ] **Step 2: Store and README notes.** The toolbar button opens the sidebar and offers to link the page. Add a pre-upload smoke step: open a hunt page, press the toolbar button, choose a puzzle, confirm the chat appears; then change the dashboard in Options with the picker open and confirm the picker closes.

- [ ] **Step 3: Version.** Set `extension/manifest.json` version `1.4.1`. Run the extension suite: `versionsFile.test.js` and `firefoxManifest.test.js` pass.

- [ ] **Step 4: Build checks.** Run `cd frontend && timeout 300 npm run build` (exit 0). Run `cd extension && bash package.sh` and `bash package.sh firefox` (the second also runs `web-ext lint`, which must report 0 errors). Expect `dist/puzzle-chat-1.4.1.zip` and `dist/puzzle-chat-firefox-1.4.1.zip`.

- [ ] **Step 5: Commit** `feat(extension): version 1.4.1 — privacy disclosure for page linking, store smoke notes`. The `dist/` zips are not committed; check `git status`.

## Verification (after Task 8)

- Full python suite: `timeout 600 pipenv run python -m pytest tests/ -q > /tmp/test.log 2>&1` passes.
- `pipenv run basedpyright bot/` reports 0 errors. `pipenv run ruff check` is clean.
- `cd extension && timeout 180 npx vitest run > /tmp/ext.log 2>&1` passes, with the skipped count the same as before Task 1.
- `cd frontend && timeout 300 npx vitest run > /tmp/fe.log 2>&1` passes.
- Manual (hand to the user, on stetson): load the 1.4.1 zips and run the smoke steps from Task 8 Step 2, plus Help → sheet within 30 s (the tab stays open).
