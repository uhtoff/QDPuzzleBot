# Extension 1.4.1 — review fixes before store submission

**Status:** design, awaiting approval (2026-12-01). Supersedes submitting 1.3.1 or 1.4.0 as-is.

## Intent

An external review found two tab-folding bugs present in 1.3.1 and 1.4.0, and eleven issues in the
1.4.0 link-a-page work. All thirteen were checked against staging and confirmed (the two folding
bugs reproduced with the real `background.js` in the `backgroundFold.test.js` harness). Fix them,
ship as **1.4.1**, and submit that to Chrome and Firefox. 1.3.1 is never submitted.

Phase 2 (chat on every page + Close solved via per-site grant) is **out of scope** — 1.5.0, after
this ships (see `docs/PLANS.md`, set-URL row, "DECIDED 2026-12-01").

## Goals / non-goals

- Goal: every confirmed finding fixed, each with a test that fails before the fix where a test seam exists.
- Non-goal: new features, new permissions, migrations.
- Anti-goal: a fix that weakens existing fold behaviour (Sheets' own `#gid` rewrites must still fold).

## Approaches

Considered: (a) one release with all fixes (chosen — user, 2026-12-01: "fix 1.4.1 first");
(b) bundle into 1.5.0 with phase 2 (rejected — delays solvers, mixes a permission prompt into the
same store review); (c) fix 1.3.1 separately (rejected — never submitted, 1.4.x supersedes it).

## Fixes

### Tab folding (both releases)
1. **Deliberate navigation closes the user's tab** — `extension/src/lib/tabUpdate.js` (~37/46).
   Record the spreadsheet id of a candidate's first http(s) page; fold only when that first page
   was a sheet and the tab's now-registered spreadsheet is the same one. Help → sheet never folds;
   `#gid` rewrites still do.
2. **Stale registry redirects the kept tab** — `stillTarget` (`extension/src/background.js` ~781)
   reads the live kept tab and requires `parseSheetUrl(tab.pendingUrl || tab.url)` to be the same
   spreadsheet with no pending off-sheet navigation; same `pendingUrl` check for the duplicate.

### 1.4.0 picker / panel
3. **Wrong dashboard after origin change** — panel `reset` calls `dropLink()`; `loadPicker` records
   the origin and `doLink` aborts if `getOrigin()` differs.
4. **Overwriting another solver's correction** — panel sends `expected_url` (the URL it listed);
   `set_puzzle_link` (`bot/web/actions.py` ~912) compares under `puzzle_lock`, 409 `url_changed`
   with the current URL; panel asks before replacing. Field optional, so the dashboard is unchanged.
5. **Sheetless relink keeps old chat** — `linkedPage` (`background.js` ~1149-1176):
   `else pageTabs.remove(tabId)` (and for the created tab), then refresh.
6. **Stale picker after tab switch / navigation** — `get` handler posts a pending request only if
   its tab and URL match the active tab; `doLink` re-checks the tab; background sends `linkDrop`
   when the request's tab changes URL.
7. **Close solved skips a just-linked page** — `canClose` (`extension/src/lib/closeSolved.js`):
   a readable URL keeps the tab only if it is a sheet or the dashboard board; still refuse while
   loading / `pendingUrl` set.
8. **Teams indistinguishable in the chooser** — `/api/page-match` adds `team` (guild name; the
   hunt role's name when two candidates share a guild) to candidates and `hunt`; panel shows
   "Hunt — Team" when present.

### Server
9. **Mini URL propagates to other teams' top-level puzzles** — `_share_url_with_teams`
   (`bot/core/puzzle_service.py` ~3834): return `[]` when the source has a `parent_puzzle_id`.
   Covers `!link` and the web route.
10. **Partial cross-team update** — same function: the Sheets update gets its own try/except, so a
    committed sibling URL is always followed by `refresh_info`, `board_changed` and the audit append.

### Privacy and docs
11. **Public policy contradicts the extension** — `frontend/src/pages/Privacy.tsx` (~82, 107-108,
    125): disclose `activeTab` and that the page address and title are sent when the picker opens.
    **My call:** also move `page-match` to POST with a JSON body (keep GET working for unpacked
    1.4.0 test copies), so addresses stay out of access logs, and say so in the policy.
12. **Firefox smoke notes** — `extension/store/amo-notes.md:50`, `extension/README.md:61`: toolbar
    opens the sidebar and offers the picker; add a picker step to the pre-upload smoke test.
13. Version 1.4.1 in `extension/manifest.json`; rebuild both zips; `versions.json` stays at 1.3.0
    until store approval.

## Left to the builder

Test placement (`backgroundFold.test.js` harness for 1, 2, 5, 6; unit tests for 3, 7; pytest for
4, 8, 9, 10, 11-route), commit granularity, exact wording of the policy and panel copy.
