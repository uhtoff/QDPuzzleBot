import { parseSheetUrl } from "./sheetUrl.js";
import { normalisePageUrl, siteOf } from "./pageKeys.js";

// May a lookup result for `spreadsheetId` be written back? Only if the tab is
// still registered for that same spreadsheet (a closed tab must not be resurrected).
export function shouldApplyLookup(current, spreadsheetId) {
  return !!current && current.spreadsheetId === spreadsheetId;
}

// Is it still safe to close `tab` as the solved puzzle `spreadsheetId`?
// A tab still loading, or about to navigate (pendingUrl) anywhere but the same
// spreadsheet, is not safe to close.
export function shouldCloseTab(tab, spreadsheetId) {
  if (!tab || tab.status === "loading") return false;
  if (tab.pendingUrl && parseSheetUrl(tab.pendingUrl)?.spreadsheetId !== spreadsheetId) return false;
  return parseSheetUrl(tab.url ?? "")?.spreadsheetId === spreadsheetId;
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
export function canClose(item, tab, isBoardUrl = () => false, judge = () => null) {
  if (item.kind === "page") {
    if (!tab || tab.status === "loading" || tab.pendingUrl) return false;
    const g = tab.url ? judge(tab) : null;
    if (g) {
      // "Show its chat here" named another puzzle on this page: the solver says it is not this one.
      if (g.override && g.puzzleId !== item.puzzleId) return false;
      // Only the URL it was opened with, or exactly its puzzle's stored link: a key match is not enough.
      const on = (u) => !!u && normalisePageUrl(tab.url) === normalisePageUrl(u);
      return on(item.openedUrl) || on(item.storedUrl);
    }
    // A remembered page that moved to a readable URL on another site is the solver's own navigation: keep it.
    if (tab.url && item.openedUrl && siteOf(tab.url) !== siteOf(item.openedUrl)) return false;
    return !tab.url || (!parseSheetUrl(tab.url) && !isBoardUrl(tab.url));
  }
  if (item.kind === "keyed") {
    if (!tab || tab.status === "loading" || tab.pendingUrl || !tab.url) return false;
    if (parseSheetUrl(tab.url) || isBoardUrl(tab.url)) return false;
    if (!item.storedUrl || normalisePageUrl(tab.url) !== normalisePageUrl(item.storedUrl)) return false;
    return judge(tab)?.puzzleId === item.puzzleId;
  }
  return shouldCloseTab(tab, item.spreadsheetId);
}
