import { parseSheetUrl } from "./sheetUrl.js";

// A sheet that has moved (server: sheet engine stage 3). The by-sheet lookup, asked with
// `moved=1`, answers an address a tab has left with `moved: true` and `moved_to`, the link to
// the tab's current place. These decide what the extension does with that.

// The URL to send a browser tab on to, or null to leave it alone. Only when the answer says
// the sheet moved, names a sheet URL, and the tab is STILL on the address the lookup was made
// for (same spreadsheet, same gid): the person may have gone elsewhere while it was in flight.
// Never the address the tab is already on, so an answer can never loop.
export function movedTarget({ res, asked, currentUrl }) {
  if (!res || res.moved !== true || typeof res.moved_to !== "string") return null;
  const target = parseSheetUrl(res.moved_to);
  const now = parseSheetUrl(currentUrl ?? "");
  if (!target || !now || !asked) return null;
  if (now.spreadsheetId !== asked.spreadsheetId || (now.gid ?? null) !== (asked.gid ?? null)) return null;
  if (target.spreadsheetId === now.spreadsheetId && (target.gid ?? null) === (now.gid ?? null)) return null;
  return res.moved_to;
}

// The tabs showing one of these puzzles' sheets, from the registry's entries: what a
// `sheet_moved` push names. A hunt page the extension opened (`page`), a board's drawer
// (`drawer`) and the hunt's own spreadsheet on a tab that is no puzzle's (`hunt_sheet`) are
// not a puzzle's sheet tab.
export function tabsOfPuzzles(entries, puzzleIds) {
  const ids = new Set(Array.isArray(puzzleIds) ? puzzleIds : []);
  return entries
    .filter(([, e]) => !!e && !e.page && !e.drawer && e.hunt_sheet !== true && !!e.spreadsheetId && ids.has(e.id))
    .map(([tabId]) => tabId);
}
