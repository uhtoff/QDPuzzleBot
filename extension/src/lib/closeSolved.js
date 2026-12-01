import { parseSheetUrl } from "./sheetUrl.js";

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
export function canClose(item, tab, isBoardUrl = () => false) {
  if (item.kind === "page") {
    if (!tab || tab.status === "loading" || tab.pendingUrl) return false;
    return !tab.url || (!parseSheetUrl(tab.url) && !isBoardUrl(tab.url));
  }
  return shouldCloseTab(tab, item.spreadsheetId);
}
