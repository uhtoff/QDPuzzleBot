# Fewer browser tabs in a tabs hunt — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In a tabs hunt, a new browser tab on a sheet another tab is already showing folds into
that tab, and Close solved closes tabs currently on a solved puzzle's sheet (keeping one).

**Architecture:** Extension-only. Part 1 widens the existing new-tab fold (`registry.reuseTarget` →
`maybeReuse` → `foldDuplicate`) to tabs-mode puzzle entries, bound to spreadsheet **and gid**.
Part 2 widens `closeSolved` to tabs-mode registry entries, re-checking the gid before closing, and
adds a pure keep-one rule.

**Tech Stack:** plain ES modules in `extension/src`, Vitest (`extension/test`).

**Spec:** `docs/superpowers/specs/2026-12-14-tabs-hunt-sheet-tabs-design.md`

## Global Constraints

- Tabs-mode entry = registry entry with `sheet_mode === "tabs"` and not `page`/`drawer`/`hunt_sheet`.
- A tab's sheet is read from its **live** URL (`parseSheetUrl(tab.url)` → `{spreadsheetId, gid}`),
  not only the registry.
- A tabs-mode entry with `gid == null` never folds and never closes.
- Unchanged: files-mode fold and close; the hunt-sheet fold (`findHuntSheetTab`, `gidSwitchUrl`);
  "a window's only tab is never closed"; pressed-hunt scoping of Close solved.
- No server change. No manifest version bump in this plan (released with the next extension release).
- Run tests: `cd extension && timeout 180 npx vitest run <files> > /tmp/ext-test.log 2>&1`
  (whole suite at the end of each task: `timeout 300 npx vitest run > /tmp/ext-test.log 2>&1`).
  Compare the skipped count with the run before the task; a new skip is a failure.

## Review Focus

1. **Registry lag** — the existing tab was clicked to another sheet but the registry still says the
   old gid: a new tab on the old gid must NOT fold into it (Task 1, test "kept tab moved to another
   sheet in Sheets").
2. **Hunt-sheet vs puzzle sheet on one spreadsheet** — in a tabs hunt both live on the same
   spreadsheet; a REFERENCE link must still fold only into a non-puzzle tab, and a puzzle link never
   into a REFERENCE tab (existing tests in `registry.test.js` keep passing; Task 1 adds the
   tabs-mode pair).
3. **Every tab of the spreadsheet on solved sheets, across two windows** — exactly one survives
   (Task 2, test "keeps one tab of the spreadsheet across windows").
4. **A tab switched sheet between lookup and close** — kept (Task 2, `shouldCloseTab` gid test and
   background test "switched to an unsolved sheet before closing").
5. **Solved spreadsheet** — a tab on the solved spreadsheet at the solved puzzle's gid is a
   different spreadsheet id; keep-one is per spreadsheet id, so it is not counted against the live
   spreadsheet (Task 2, `keepOneSheetTab` test with two spreadsheet ids).

---

### Task 1: Fold a new tab onto the same tabs-mode sheet

**Files:**
- Modify: `extension/src/lib/registry.js` (`reuseTarget`, new `findTabsTab`)
- Modify: `extension/src/background.js` (`maybeReuse`, ~line 995–1062)
- Modify: `extension/src/lib/sheetUrl.js` (new `sheetKeyOf`)
- Test: `extension/test/registry.test.js`, `extension/test/sheetUrl.test.js`, `extension/test/backgroundFold.test.js`
- Docs: `extension/README.md` (the "A tab showing a tabs-mode puzzle is never reused" sentence and
  "Tabs-mode hunts: only the chat panel applies"), `docs/user-guide.md` (tab-folding section that
  ends "A tab showing a puzzle that is a tab of a shared spreadsheet is never taken over this way.")

**Interfaces:**
- Produces: `registry.findTabsTab(spreadsheetId: string, gid: number, excludeTabId?: number): number | null`
- Produces: `sheetKeyOf(url: string): string | null` — `"<spreadsheetId>#<gid>"` for a sheet URL with
  a gid, else null.
- Produces: `registry.reuseTarget(newTabId, spreadsheetId, windowTabCount)` now returns
  `findTabsTab(spreadsheetId, entry.gid, newTabId)` for a tabs-mode entry with a gid.

- [ ] **Step 1: Write the failing unit tests**

`sheetUrl.test.js`:
```js
it("sheetKeyOf keys a sheet URL by spreadsheet and gid", () => {
  expect(sheetKeyOf("https://docs.google.com/spreadsheets/d/AAA/edit?gid=7#gid=7")).toBe("AAA#7");
  expect(sheetKeyOf("https://docs.google.com/spreadsheets/d/AAA/edit")).toBeNull();
  expect(sheetKeyOf("https://example.com/")).toBeNull();
});
```

`registry.test.js`, inside `describe("reuseTarget")` — **replace** the tabs-mode half of
"is null for the same tab, an unknown sheet, or tabs-mode puzzles" (its entries had no gid, so it
pinned "tabs mode never folds"; the contract is now "folds only onto the same gid"). Keep its
files-mode assertions. New test:
```js
it("a tabs-mode puzzle folds only into a tab on the same gid", () => {
  const t = (id, gid) => p(id, "s1", null, { sheet_mode: "tabs", gid });
  const r = createRegistry();
  r.set(1, t(10, 7));
  r.set(2, t(11, 8));
  r.set(3, t(10, 7));
  expect(r.reuseTarget(3, "s1", 3)).toBe(1);   // same gid
  r.set(4, t(12, 9));
  expect(r.reuseTarget(4, "s1", 3)).toBeNull(); // no tab on gid 9
  r.set(5, t(10, null));
  expect(r.reuseTarget(5, "s1", 3)).toBeNull(); // no gid: never folds
  expect(r.reuseTarget(3, "s1", 1)).toBeNull(); // only tab in its window
});
it("tabs-mode puzzles and hunt-sheet tabs of one spreadsheet never fold into each other", () => {
  const r = createRegistry();
  r.set(1, { spreadsheetId: "s1", gid: 5, hunt_sheet: true });
  r.set(2, p(10, "s1", null, { sheet_mode: "tabs", gid: 5 }));
  expect(r.reuseTarget(2, "s1", 3)).toBeNull();
  r.set(3, { spreadsheetId: "s1", gid: 7, hunt_sheet: true });
  r.set(4, p(11, "s1", null, { sheet_mode: "tabs", gid: 7 }));
  expect(r.reuseTarget(3, "s1", 3)).toBe(1); // hunt-sheet into hunt-sheet, as today
});
it("findTabsTab never picks a puzzle-page tab", () => {
  const r = createRegistry();
  r.set(6, { ...p(10, "s1", null, { sheet_mode: "tabs", gid: 7 }), page: true });
  expect(r.findTabsTab("s1", 7)).toBeNull();
});
```

- [ ] **Step 2: Run them; expect failures** (`sheetKeyOf` / `findTabsTab` not defined, first test null).

- [ ] **Step 3: Implement** `sheetKeyOf` in `sheetUrl.js` (via `parseSheetUrl`), `findTabsTab` and the
  tabs-mode branch of `reuseTarget` in `registry.js` (after the `hunt_sheet` branch, before the
  `sheet_mode !== "files"` return). Update the comment block above `findHuntSheetTab`.

- [ ] **Step 4: Run the unit tests; expect PASS.**

- [ ] **Step 5: Write the failing background tests** in `backgroundFold.test.js`.

Fixture: add `const TABS_SS = "TABSSS";` and, in `fakeFetch`'s second by-sheet block, answer
`TABS_SS` by gid: gid 7 → `{ id: 7, name: "Plain", solved: solvedIds.has(7), channel_id: "27", hunt_uid: "h1", sheet_mode: "tabs" }`,
gid 8 → id 8 "Kid" (same shape), any other gid → the `hunt_sheet` answer used for `HUNT_SS`. Update
the comment above `fakeFetch`. New tests in `describe("background: folding a new tab into an open one …")`:

```js
it("folds a tabs-hunt link onto a tab already showing that sheet", async () => {
  const kept = fake.existing(rewritten(TABS_SS, 7));
  fake.existing("https://example.com/");
  await start();
  const dup = fake.clickLink(sheet(TABS_SS, 7), rewritten(TABS_SS, 7));
  await settle();
  expect(fake.tabs.has(dup)).toBe(false);
  expect(fake.tabs.get(kept).active).toBe(true);
  expect(fake.tabs.get(kept).url).toBe(rewritten(TABS_SS, 7));
});
it("opens a tabs-hunt link to another sheet as a new tab", async () => {
  const other = fake.existing(rewritten(TABS_SS, 8));
  fake.existing("https://example.com/");
  await start();
  const dup = fake.clickLink(sheet(TABS_SS, 7), rewritten(TABS_SS, 7));
  await settle();
  expect(fake.tabs.has(dup)).toBe(true);
  expect(fake.tabs.get(other).url).toBe(rewritten(TABS_SS, 8));
  expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
});
it("kept tab moved to another sheet in Sheets: a link to its old sheet is not folded", async () => {
  const t1 = fake.existing(rewritten(TABS_SS, 7));
  fake.existing("https://example.com/");
  await start();
  fake.tabs.get(t1).url = rewritten(TABS_SS, 8); // live URL moved; registry not told yet
  const dup = fake.clickLink(sheet(TABS_SS, 7), rewritten(TABS_SS, 7));
  await settle();
  expect(fake.tabs.has(dup)).toBe(true);
  expect(fake.tabs.get(t1).url).toBe(rewritten(TABS_SS, 8));
});
it("a REFERENCE link in a tabs hunt never folds into a puzzle tab", async () => {
  const puzzle = fake.existing(rewritten(TABS_SS, 7));
  fake.existing("https://example.com/");
  await start();
  const ref = fake.clickLink(sheet(TABS_SS, 5), rewritten(TABS_SS, 5));
  await settle();
  expect(fake.tabs.has(ref)).toBe(true);
  expect(fake.tabs.get(puzzle).url).toBe(rewritten(TABS_SS, 7));
});
```

- [ ] **Step 6: Run** `backgroundFold.test.js`; expect the first test to FAIL (new tab kept), others may pass.

- [ ] **Step 7: Implement in `maybeReuse`.** Accept tabs-mode entries with a gid (change the
  `not a files-mode or hunt sheet` bail to also allow them). For a tabs-mode entry, bind the fold to
  `key = sheetKeyOf(tab.url)` (bail if null or ≠ `${spreadsheetId}#${entry.gid}`), pass `switchTo: null`,
  and make `stillTarget` / `currentSheet` compare `sheetKeyOf(...)` of the kept and new tabs' live
  URLs (and `pendingUrl`, as the spreadsheet checks do) instead of the spreadsheet id. Files-mode and
  hunt-sheet paths keep comparing the spreadsheet id exactly as now. Update the comment above
  `maybeReuse`.

- [ ] **Step 8: Run** `backgroundFold.test.js registry.test.js sheetUrl.test.js tabUpdate.test.js foldTab.test.js`; expect PASS.

- [ ] **Step 9: Mutation check.** Make `findTabsTab` ignore the gid; confirm "opens a tabs-hunt link
  to another sheet as a new tab" goes red. Make `stillTarget` compare the registry gid instead of the
  live URL; confirm "kept tab moved to another sheet" goes red. Restore both by editing back.

- [ ] **Step 10: Docs.** README: replace the two sentences named above with: in a tabs hunt, a new
  tab on a sheet another tab already shows folds into that tab; a link to another sheet opens
  normally. User guide: replace the "never taken over this way" sentence with the solver-facing
  equivalent (plain words, no "gid": "a tab already on that puzzle's sheet").

- [ ] **Step 11: Whole suite** (`timeout 300 npx vitest run`), skipped count unchanged; commit.

```bash
git add extension/src/lib/registry.js extension/src/lib/sheetUrl.js extension/src/background.js extension/test/registry.test.js extension/test/sheetUrl.test.js extension/test/backgroundFold.test.js extension/README.md docs/user-guide.md
git commit -m "feat(extension): in a tabs hunt, a new tab on an already-open sheet folds into it"
```

---

### Task 2: Close solved closes tabs on a solved tabs-hunt sheet, keeping one

**Files:**
- Modify: `extension/src/lib/closeSolved.js` (`shouldCloseTab`, `closeVerdict` sheet branch, new `keepOneSheetTab`)
- Modify: `extension/src/background.js` (`closeSolved`, ~1646–1790)
- Test: `extension/test/closeSolved.test.js`, `extension/test/backgroundFold.test.js`
- Docs: `extension/README.md` ("Close solved tabs" … "(files-mode only; …"), `docs/user-guide.md`
  ("Close solved tabs still works there, but closes only solved puzzles' pages, never the shared
  spreadsheet." and the "Close solved tabs closes, for the hunt…" list)

**Interfaces:**
- Consumes: `TABS_SS` fixture from Task 1.
- Produces: `shouldCloseTab(tab, spreadsheetId, gid = undefined): boolean` — with `gid` given, the
  tab's live (and pending) URL must also be on that gid.
- Produces: `keepOneSheetTab(closingTabs: Tab[], openSheetTabs: Tab[]): number[]` — tab ids to
  spare: for each spreadsheet id, if every tab in `openSheetTabs` on that spreadsheet is in
  `closingTabs`, spare the one with the highest `lastAccessed` (missing = 0; tie → lowest id).
  Applied only to tabs-mode items.
- Sheet items in `solved` gain `gid` (tabs-mode only; files-mode items carry none, so
  `shouldCloseTab` ignores the gid for them as today).

- [ ] **Step 1: Write the failing unit tests** (`closeSolved.test.js`):
```js
it("with a gid, keeps a tab now on another sheet of the spreadsheet", () => {
  const g = (ss, gid) => `https://docs.google.com/spreadsheets/d/${ss}/edit#gid=${gid}`;
  expect(shouldCloseTab({ url: g("A", 7) }, "A", 7)).toBe(true);
  expect(shouldCloseTab({ url: g("A", 8) }, "A", 7)).toBe(false);
  expect(shouldCloseTab({ url: g("A", 7), pendingUrl: g("A", 8) }, "A", 7)).toBe(false);
  expect(shouldCloseTab({ url: g("A", 8) }, "A")).toBe(true); // no gid: files mode, as before
});
describe("keepOneSheetTab", () => {
  const t = (id, ss, lastAccessed) => ({ id, url: `https://docs.google.com/spreadsheets/d/${ss}/edit#gid=1`, lastAccessed });
  it("spares the most recently used tab when every tab of a spreadsheet would close", () => {
    const a = t(1, "A", 10), b = t(2, "A", 30);
    expect(keepOneSheetTab([a, b], [a, b])).toEqual([2]);
  });
  it("spares nothing when another tab of that spreadsheet stays open", () => {
    const a = t(1, "A", 10), b = t(2, "A", 30);
    expect(keepOneSheetTab([a], [a, b])).toEqual([]);
  });
  it("counts each spreadsheet on its own (live vs solved spreadsheet)", () => {
    const a = t(1, "A", 10), s = t(2, "S", 5), a2 = t(3, "A", 1);
    expect(keepOneSheetTab([a, s], [a, s, a2])).toEqual([2]);
  });
});
```

- [ ] **Step 2: Run; expect failures.**

- [ ] **Step 3: Implement** the gid check in `shouldCloseTab`, pass `item.gid` from the sheet branch
  of `closeVerdict`, and `keepOneSheetTab` (group by `parseSheetUrl(tab.url).spreadsheetId`).

- [ ] **Step 4: Run unit tests; expect PASS.**

- [ ] **Step 5: Write the failing background tests** (new `describe("background: Close solved in a tabs hunt")`,
  using `pressOn("h1")` and `solvedIds`; each also opens `fake.existing("https://example.com/")` so
  windows never empty):
  - "closes a tab on a solved sheet, keeps one on an unsolved sheet": tabs on `TABS_SS` gid 7 and 8,
    solve 7 → gid-7 tab gone, gid-8 tab open.
  - "two tabs on the solved sheet: one closes, one stays": two `TABS_SS` gid 7 tabs, `lastAccessed`
    10 and 30 → the 30 one stays.
  - "keeps one tab of the spreadsheet across windows": gid-7 tab in window 1, gid-7 tab in window 2
    (plus an example.com tab in each) → exactly one `TABS_SS` tab left.
  - "switched to an unsolved sheet before closing": hold the by-sheet answer with `sheetGate`-style
    gating extended to `TABS_SS` (or move the tab's `url` to gid 8 inside a wrapped `chrome.tabs.get`)
    → tab kept.
  - Existing "never closes a tabs hunt's spreadsheet, though its puzzle is solved (user, 2026-12-09)"
    must still pass unchanged (P1SS has no `sheet_mode`, so it is not a tabs-mode entry). Update only
    its comment: the 2026-12-09 rule is superseded for tabs-mode sheets by this spec (2026-12-14);
    the shared spreadsheet is still never left without a tab.

- [ ] **Step 6: Run; expect the first three to FAIL.**

- [ ] **Step 7: Implement in `closeSolved`.** Widen the `entries` filter to also take
  `e.sheet_mode === "tabs" && e.gid != null` (same `page`/`drawer`/`otherHunt` exclusions); push
  `gid: entry.gid` on tabs-mode sheet items. After `const tabs = await stillSolved(solved, true)`, query
  `chrome.tabs.query({ url: "https://docs.google.com/spreadsheets/*" })`, call `keepOneSheetTab` on the
  tabs-mode items' tabs, and drop the spared ids from `solved` before the per-window loop. Log spared
  ids with `debugLog("close.item", { kind: "sheet", tabId, verdict: "keep", reason: "last tab of its spreadsheet" })`.

- [ ] **Step 8: Run** `closeSolved.test.js backgroundFold.test.js`; expect PASS.

- [ ] **Step 9: Mutation check.** Remove the gid argument at the `closeVerdict` call; confirm
  "switched to an unsolved sheet" goes red. Make `keepOneSheetTab` return `[]`; confirm "two tabs on
  the solved sheet" goes red. Restore.

- [ ] **Step 10: Docs.** README: drop "files-mode only" from the Close solved sentence; say it also
  closes, in a tabs hunt, tabs showing a solved puzzle's sheet, always leaving one tab of the
  spreadsheet. User guide: replace the "never the shared spreadsheet" sentence and add a bullet to
  the "Close solved tabs closes…" list in the same plain style.

- [ ] **Step 11: Whole suite**, skipped count unchanged; commit.

```bash
git add extension/src/lib/closeSolved.js extension/src/background.js extension/test/closeSolved.test.js extension/test/backgroundFold.test.js extension/README.md docs/user-guide.md
git commit -m "feat(extension): Close solved closes tabs on a solved tabs-hunt sheet, keeping one"
```

---

### Task 3: Hand-test script

**Files:** Create `docs/superpowers/plans/2026-12-14-tabs-hunt-sheet-tabs-handtest.md` (tracked).

Setup: a tabs hunt on test (e.g. Scratch 3) with puzzles Plain and Kid, unpacked build loaded over
the usual per-machine folder. State that the script has not been run.

Checks (fold first — they rest on Sheets' real URL rewriting, which tests only mock):
1. Tab on Kid; click Kid's sheet link in Discord → no new tab; the Kid tab comes forward.
2. Tab on Kid; click Plain's link → a new tab opens on Plain.
3. Tab opened on Plain, clicked across to Kid inside Sheets; click Plain's link → a new tab opens.
4. "Work on this puzzle" for Kid from the dashboard with a Kid tab open → switches to it.
5. Solve Plain (no solved spreadsheet configured); tabs on Plain and Kid; Close solved → Plain's tab closes.
6. Two tabs both on Plain; Close solved → one stays.
7. With a solved spreadsheet configured: leave a tab on Plain, solve it, note what Sheets shows in
   that tab and its address, then press Close solved and record what happened.

Commit: `git commit -m "docs(plans): hand-test script for tabs-hunt folding and Close solved"`.
