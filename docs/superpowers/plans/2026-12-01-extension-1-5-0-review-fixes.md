# Extension 1.5.0 review fixes (external review, 2026-12-01)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Fix the ten confirmed findings from the external review of 1.4.1 (e082e784) and 1.5.0 (b318b2e1) before any store release. 1.4.1 will not be released on its own. These fixes ship as 1.5.0, so the version stays 1.5.0.

**Spec:** `docs/superpowers/specs/2026-12-01-extension-1-5-0-chat-on-every-page-design.md`. Where this plan disagrees with the spec, this plan wins. Rulings the user made on 2026-12-01:
- **R1:** Close solved may close a page the extension never opened ("keyed") **only when the page's address equals that puzzle's stored link**. Key matching still decides which chat to show.
- **R2:** duplicate folding treats a tab as navigated by the user as soon as it reports a page whose address is hidden. Losing folding for a blank new tab where a sheet URL is typed is accepted.
- **R3:** skip 1.4.1 and release 1.5.0 only.

## Global Constraints

- The worktree is `/home/russ/projects/puzzbot/.claude/worktrees/review-fixes-150` (branch `review-fixes-150`, off local staging b318b2e1). It is already bootstrapped.
- Commands: wrap each in `timeout`, write the output to `/tmp/rf-*.log`, then read the file.
  - python: `timeout 180 pipenv run python -m pytest <file> -q`
  - types: `timeout 300 pipenv run basedpyright bot/` must give 0 errors
  - lint: `pipenv run ruff check`
  - extension: `cd extension && timeout 180 npx vitest run [file]`. The baseline is 514 passed, 0 skipped, and the skipped count must stay 0.
- Do not change the manifest: version stays 1.5.0 and no permissions change. Add no migration.
- Every behavioural fix needs a test that fails before the fix and passes after it. For each such test, mutation-check that it goes red for the right reason, then restore the code by editing it back.
- Leave the 1.4.1 paths alone except for the fix each item names. Existing tests stay green. If an existing test has to change, state why.
- Fake tabs in the `backgroundFold.test.js` harness carry `url`. To model Chrome withholding the address, add an option to create or update a tab with `url: undefined` (no host access).

---

### Task 1: Server — link retry completes its follow-up work, and the key table carries each puzzle's stored link

**Finding C:**
- `bot/web/actions.py` (~932-946, the link route) together with `puzzle_service.set_puzzle_url` (~3811): the database row is committed before `gsheet_cog.update_puzzle`.
- When Sheets fails, the route returns 500 before `_audit`, `web_refresh_info` and the background `_share_link_in_background` run.
- A retry then hits `current.strip() == url` and returns `{"ok": True}` straight away.

**Fix C:** the route must never report success while the follow-up work is undone. Either:
- (i) Catch the Sheets failure inside the URL-set path: log it, carry on with audit, refresh and share, and return ok. This mirrors how sharing already tolerates Sheets errors.
- (ii) Let the "already set" path run the idempotent follow-up work instead of returning early.

Prefer (i) if the Sheets cell update is already retried by a later sync. Check this and say which you chose and why.

Test: the Sheets update raises → the response is not a bare early-ok, and audit, refresh and share are invoked. A retry after a failure also completes them.

**Finding 1 (server half, R1):** add `"url"` to every puzzle entry in `GET /api/page-keys`. It is the puzzle's stored URL as-is, guessed or hand-set, and `""` when blank.
- Update `tests/test_page_keys_route.py`: the shape test's puzzle key set gains `url`. That is a stated contract change, and the assertion stays exact.
- Add a test that `url` is the stored value.

- [ ] Write failing tests. Implement. Run `tests/test_page_keys_route.py`, `tests/test_page_match_route.py` and the link-route test file (find it, e.g. `grep -l "expected_url" tests/`). basedpyright, ruff.
- [ ] Commit `fix(web): a link whose Sheets write fails still audits, refreshes and shares; page keys carry each puzzle's stored link`

### Task 2: Extension — Close solved never closes a page on weak evidence

Files:
- `extension/src/lib/pageKeys.js` (`judgeTab`)
- `extension/src/lib/closeSolved.js` (`canClose`)
- `extension/src/background.js` (`closeSolved` keyed pass ~1381-1390, `linkedPage` ~1340-1355)
- tests: `closeSolved.test.js`, `pageKeys.test.js`, `backgroundFold.test.js`

**Finding 1 (R1):** a `"keyed"` item may close only when `normalisePageUrl(tab.url) === normalisePageUrl(puzzle.url)` for the solved puzzle, using the table's new `url` field, and that puzzle's `url` is non-blank. A key match alone no longer closes anything. Keep the other keyed guards (loading, pendingUrl, sheet, board).
- Pass the solved puzzle's stored URL into the keyed item, e.g. `{kind: "keyed", tabId, puzzleId, storedUrl}`.
- Test (`canClose`): the reviewer's example. Stored paths `alpha.html`, `bravo`, `charlie`, with puzzle 1 solved:
  - a `/rules.html` tab stays open;
  - a tab on exactly puzzle 1's stored URL closes, including with a trailing `/` or `#frag`.
- Harness test: rework the existing "closes a hand-opened page of a solved puzzle" so the hand-opened tab is on the stored URL. Add the rules.html-style keep case.

**Finding 2:**
- On unsolved A's page the user right-clicks a link to B and chooses "Make this its page". `linkedPage` registers the created tab and ALSO `pageTabs.add(tabId /* A */, sheetB, msg.pageUrl /* A's URL */)`.
- When B is solved, A's tab closes through the `openedUrl` exact-URL rule. The same happened in 1.4.1, where it was broader.
- **Fix:** when the link request carried a `linkUrl`/`openUrl` (a tab was opened for it), register only the created tab, never the source tab.
- Test (harness): A's tab survives Close solved once B is solved, and the created B tab closes.

**Finding 7:**
- `judgeTab` returns `null` for any tab on the dashboard origin.
- The keyed pass skips the dashboard origin, mirroring `refreshTab`'s exclusion.
- Pass the origin in, and keep the helper pure.
- Test: dashboard host listed and granted as a hunt site, with a `/help/...` URL containing a solved puzzle's key → stays open.

- [ ] Failing tests, implement, run the three files and then the whole extension suite.
- [ ] Commit `fix(extension): Close solved closes an unopened page only on its puzzle's exact stored link, never the source tab of a right-click link, never the dashboard`

### Task 3: Extension — picker, composer and feedback go to the right place

Files:
- `extension/src/lib/api.js` (`request`, `apiSend`, `apiGet`, the CSRF retry)
- `extension/src/panel.js` (`loadPicker` ~512, `doLink` ~654-680, `sendDraft` ~203)
- `extension/src/background.js` (`resetDashboardState`, `refreshTab` granted branch ~810-830, `handleLinkPress` ~1300)
- `extension/src/lib/linkPicker.js` and `extension/src/lib/tabRefresh.js` as needed

**Finding A:**
- The picker checks the origin, then `apiSend` re-reads it for the write and again for the CSRF retry. A dashboard switch in between misroutes the write.
- **Fix:**
  - `request()`, `apiSend()` and `apiGet()` accept an optional explicit `origin`, and a request with one never re-reads it. The CSRF token fetch and the retry use that same origin.
  - `loadPicker` and `doLink` pass `pickerOrigin`.
  - `resetDashboardState` clears queued `linkRequests`.
- Tests:
  - api: with an explicit origin, the write and the retry go to it even if the stored origin changes mid-flight.
  - harness: a queued link request is dropped on an origin switch.

**Finding 3:**
- In a granted-site tab, navigating from puzzle A's page to B's leaves A's registry entry and `channelId` in place until B's lookup returns, so `sendDraft` can post to A.
- **Fix:** in `refreshTab`'s granted branch, when the resolved target differs from the tab's current registry entry (different `keyed` id or sheet), do the following BEFORE awaiting the lookup, mirroring `invalidateOnNavigate`:
  - call `lookupGen.begin(tabId)`;
  - drop the entry;
  - post the loading snapshot.

  Also cover a change to "none".
- Test (harness): with B's lookup gated, the panel's snapshot during the wait has no puzzle/channel (loading state). Tie this to the composer if a pure helper decides sendability. Otherwise assert on the snapshot the panel would send to.

**Finding 6:**
- A right-click on a link computes `pressContext` from the TAB url but logs `page_url = linkUrl`, so the audit pairs B's URL with A's match and title.
- **Fix:** when the press has a `linkUrl`, compute `granted` and `matched` from `linkUrl`, and send `title: ""` in the feedback body.
- Test: `pressContext`/`feedbackBody`, or the `handleLinkPress` harness. A link press carries a match computed for the link and an empty title.

- [ ] Failing tests, implement, run the touched files and then the whole extension suite.
- [ ] Commit `fix(extension): picker writes stay on the dashboard that listed them; switching puzzle in a tab blanks the composer at once; link feedback describes the link`

### Task 4: Extension — folding, grant offers and new hunts

Files:
- `extension/src/lib/boardReuse.js` (`arrivals` ~78)
- `extension/src/lib/tabUpdate.js` (~40-52)
- `extension/src/background.js` (`maybeReuse`/`foldDuplicate` ~860-870, `queueReuse`, `snapshot` ~792, `keyRefresher` `has` ~1554)
- `extension/src/lib/foldTab.js`
- `extension/src/lib/pageKeys.js` (`isSiteGranted`, `grantOfferFor`)

**Finding B (R2):**
- The manifest has no `tabs` permission, so an ungranted page's updates carry no URL.
- `arrivals.arrived` then treats the first READABLE URL within 30 s as the tab's first page, so a tab the user navigated to an open sheet gets folded (closed, back history and all).
- **Fix:**
  - A tab's first-page candidacy ends at its first `status` event (loading or complete) that has no readable URL. An unreadable page means the user may have been somewhere else first.
  - A queued fold carries the sheet it was queued for: `queueReuse(tabId, sheet)`. It bails if the tab's entry no longer has that sheet when it runs.
- Tests:
  - A tab created, reporting loading/complete with `url` undefined, then reaching an already-open sheet is NOT folded.
  - The existing fold tests, where the first readable URL is the sheet, still fold. State any test that had to change and why.
  - A queued fold for sheet X does not fold the tab once its entry is sheet Y.

**Finding 4a:**
- `snapshot` offers the grant from `tab.url`, which Chrome withholds before access, so the "Open page" banner never appears in real Chrome.
- **Fix:** when `tab.url` is empty, use the remembered page's stored URL (`pageTabs.get(tabId)?.url`).
- Test: the existing "opening a puzzle page on an ungranted hunt site offers the grant" harness test, re-run with the created tab's `url` hidden.

**Finding 4b:** `isSiteGranted(site, origins)` must also return true when `origins` holds `https://*.D/*` with `site === D` or `site.endsWith("." + D)`, or the exact `https://site/*`. Keep the existing wildcard rules.
- Tests:
  - `puzzles.example.org` is granted by `https://*.example.org/*`.
  - `example.org` is granted by the same pattern.
  - `badexample.org` is NOT.
  - `huntSiteRows`' `viaWildcard` stays correct: a site covered by a parent-domain grant counts as granted through a pattern other than its own. Decide whether Remove applies to it. Simplest is to show it like a wildcard grant ("Allowed via *.example.org", no Remove). Put that in the pure helper.

**Finding 5:**
- `keyRefresher` ignores board events for hunt uids missing from the cached table, so a newly created or joined hunt never gets matched until a reconnect.
- **Fix:** an unknown uid also triggers the debounced refresh. The debounce still collapses bursts. Update the existing "zz is never called" unit test to the new contract and state why.
- Test: a `board` event for an unknown uid refetches once, after the delay.

- [ ] Failing tests, implement, run the touched files and then the whole extension suite.
- [ ] Commit `fix(extension): folding never closes a tab the user navigated, grant offers work without tab access and under parent-domain grants, new hunts join the key table`

## Verification (after Task 4)
- Full python suite, basedpyright with 0 errors, and ruff clean.
- The whole extension suite with 0 skipped.
- `bash package.sh` and `bash package.sh firefox`, with web-ext lint reporting 0 errors.
- Update the manual checklist artifact for the changed behaviour:
  - Close solved closes a hand-opened page only on the exact stored link.
  - Right-click → Make this its page keeps the source tab.
  - There is a fold case.
