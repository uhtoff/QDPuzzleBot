import { parseSheetUrl } from "./sheetUrl.js";
import { normalisePageUrl, siteOf } from "./pageKeys.js";

// May a lookup result for `spreadsheetId` be written back? Only if the tab is
// still registered for that same spreadsheet (a closed tab must not be resurrected), and, given
// `gid` (a tabs hunt's sheet, where the gid is the puzzle), still for that same gid.
export function shouldApplyLookup(current, spreadsheetId, gid = undefined) {
  return !!current && current.spreadsheetId === spreadsheetId && (gid === undefined || (current.gid ?? null) === gid);
}

// Is it still safe to close `tab` as the solved puzzle `spreadsheetId`?
// A tab still loading, or about to navigate (pendingUrl) anywhere but the same
// spreadsheet, is not safe to close. With `gid` (a tabs hunt's puzzle, one sheet of a shared
// spreadsheet) the tab must also be on, and staying on, that sheet.
export function shouldCloseTab(tab, spreadsheetId, gid = undefined) {
  if (!tab || tab.status === "loading") return false;
  const on = (u) => {
    const s = parseSheetUrl(u ?? "");
    return s?.spreadsheetId === spreadsheetId && (gid === undefined || s.gid === gid);
  };
  if (tab.pendingUrl && !on(tab.pendingUrl)) return false;
  return on(tab.url);
}

// Does the "never close the last tab of its spreadsheet" rule guard this Close solved item? Only a
// tabs hunt's puzzle sheet (it carries a gid) on the hunt's live spreadsheet: every puzzle lives there.
// A sheet on the solved spreadsheet (`onSolvedSheet`, from the lookup) may lose its last tab (user,
// 2026-12-17); so may a files-mode sheet, which is one puzzle's own file.
export function keepsLastTab(item) {
  return item.kind === "sheet" && item.gid !== undefined && item.onSolvedSheet !== true;
}

// Tabs a tabs-hunt Close solved must spare: for each spreadsheet, when every open tab on it
// (`openSheetTabs`, every tab on a Google Sheets address) is in `closingTabs`, the most recently
// used one (`lastAccessed`, missing = 0; a tie goes to the lowest tab id). Returns tab ids.
export function keepOneSheetTab(closingTabs, openSheetTabs) {
  const ssOf = (t) => parseSheetUrl(t.url ?? "")?.spreadsheetId ?? null;
  const closing = new Set(closingTabs.map((t) => t.id));
  const spare = [];
  for (const ss of new Set(closingTabs.map(ssOf).filter(Boolean))) {
    // The closing tabs are open too: a failed or partial query can never close the last one.
    const byId = new Map([...openSheetTabs, ...closingTabs].filter((t) => ssOf(t) === ss).map((t) => [t.id, t]));
    const open = [...byId.values()];
    if (!open.every((t) => closing.has(t.id))) continue;
    const keep = [...open].sort((a, b) => (b.lastAccessed ?? 0) - (a.lastAccessed ?? 0) || a.id - b.id)[0];
    if (keep) spare.push(keep.id);
  }
  return spare;
}

// Which of the freshly re-checked `candidates` to close in `windowId`, and whether
// a blank tab is needed first (only if every tab in that window is being closed).
// A candidate dragged to another window meanwhile is not this window's to close.
export function planWindowClose(windowTabs, candidates, windowId) {
  const closing = candidates.filter((t) => t.windowId === windowId).map((t) => t.id);
  const needBlank = closing.length > 0 && windowTabs.every((t) => closing.includes(t.id));
  return { closing, needBlank };
}

// Is `tab` still safe to close as `item` ({kind, tabId, spreadsheetId})?
// A sheet tab must still show its spreadsheet. A hunt page the extension opened
// is closed wherever it has navigated since, but not mid-load. A readable URL that is
// a sheet or a dashboard board is kept; any other (a hunt page) is closed.
// `judge(tab)` is null off a granted hunt site, else `{puzzleId, override}` for what the page is now
// (null: a group, ambiguous or unmatched page; `override`: chosen by "Show its chat here"). On a granted site a remembered page
// (`puzzleId`, `openedUrl`, `storedUrl`) closes only while it is on its opened URL or exactly on its
// puzzle's non-blank stored link (unless "Show its chat here" named another puzzle there). A `keyed` tab (a page the extension never opened; `storedUrl`, its solved puzzle's stored
// link) closes only while it still matches that puzzle and is exactly on that non-blank link.
// Either also closes while its key match names that puzzle through an id key (`idKey`: a key that is
// not a word of the puzzle's name), with no override: the puzzle's HTML or solution page (finding 16);
// or while "Show its chat here" names that puzzle there: the solver chose it as that puzzle's page.
// An override naming another puzzle, or General, keeps it.
export function canClose(item, tab, isBoardUrl = () => false, judge = () => null) {
  return closeVerdict(item, tab, isBoardUrl, judge).close;
}

// canClose with its reason, for the decision log: `{close, reason}`.
export function closeVerdict(item, tab, isBoardUrl = () => false, judge = () => null) {
  const keep = (reason) => ({ close: false, reason });
  const close = (reason) => ({ close: true, reason });
  // The page names this puzzle, unambiguously and by key (no override), through an id key.
  const byIdKey = (g) => !!g && !g.override && g.puzzleId === item.puzzleId && !!g.idKey;
  // "Show its chat here" named this puzzle on the page: the solver chose it as this puzzle's page.
  const chosen = (g) => !!g && g.override && g.puzzleId != null && g.puzzleId === item.puzzleId;
  const CHOSEN = "you chose this page for its puzzle";
  const unsettled = () => (!tab ? "tab is gone" : tab.status === "loading" ? "still loading" : tab.pendingUrl ? "navigating" : null);
  if (item.kind === "page") {
    if (unsettled()) return keep(unsettled());
    const g = tab.url ? judge(tab) : null;
    if (g?.group) return keep("a group's page");
    if (g) {
      // "Show its chat here" named another puzzle on this page: the solver says it is not this one.
      if (g.override && g.puzzleId !== item.puzzleId) return keep("its override names another puzzle");
      // Only the URL it was opened with, or exactly its puzzle's stored link: a key match is not enough.
      const on = (u) => !!u && normalisePageUrl(tab.url) === normalisePageUrl(u);
      if (on(item.openedUrl)) return close("on the URL it was opened with");
      if (on(item.storedUrl)) return close("on its puzzle's stored link");
      if (byIdKey(g)) return close(`matches its puzzle's id key ${g.idKey}`);
      if (chosen(g)) return close(CHOSEN);
      return keep("not on its opened URL, stored link or id key");
    }
    // A remembered page that moved to a readable URL on another site is the solver's own navigation: keep it.
    if (tab.url && item.openedUrl && siteOf(tab.url) !== siteOf(item.openedUrl)) return keep("moved to another site");
    if (!tab.url) return close("a hunt page (address unreadable)");
    if (parseSheetUrl(tab.url)) return keep("now a sheet");
    if (isBoardUrl(tab.url)) return keep("now a dashboard page");
    return close("a hunt page");
  }
  if (item.kind === "keyed") {
    if (unsettled()) return keep(unsettled());
    if (!tab.url) return keep("address unreadable");
    if (parseSheetUrl(tab.url)) return keep("now a sheet");
    if (isBoardUrl(tab.url)) return keep("now a dashboard page");
    const g = judge(tab);
    if (!item.storedUrl || normalisePageUrl(tab.url) !== normalisePageUrl(item.storedUrl)) {
      if (byIdKey(g)) return close(`matches its puzzle's id key ${g.idKey}`);
      return chosen(g) ? close(CHOSEN) : keep("not on its puzzle's stored link or id key");
    }
    return g?.puzzleId === item.puzzleId ? close("on its puzzle's stored link") : keep("matches another puzzle");
  }
  return shouldCloseTab(tab, item.spreadsheetId, item.gid ?? undefined) ? close("its solved puzzle's sheet") : keep(unsettled() ?? "no longer on its puzzle's sheet");
}

// The key table Close solved judges pages with after its refetch failed: nothing in it can name a
// page's puzzle (no keys, no stored links; a group's own page is kept, as it only ever keeps a tab), so a remembered page closes only on the URL
// it was opened with or a hand override. Keeping the stale links let the last-segment rule close a
// tab that had moved on to another page (review 2026-12-08).
export function keylessTable(table) {
  return { ...table, hunts: (table?.hunts || []).map((h) => ({
    ...h, groups: (h.groups || []).map((g) => ({ ...g, keys: [] })), puzzles: (h.puzzles || []).map((p) => ({ ...p, keys: [], url: "" })) })) };
}
