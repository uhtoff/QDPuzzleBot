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

// --- A tab that left a SHARED spreadsheet (hand-test 2026-12-25) ---------------------------
//
// When the bot deletes a puzzle's tab from a spreadsheet other puzzles share (a solve move in
// a tabs hunt, an unsolve bringing it back, a sheet leaving a group's file), Google Sheets
// itself hops every browser tab showing it to a neighbouring tab, and the address changes
// with it. The `sheet_moved` push arrives a moment later, by which time the browser tab is
// registered to the neighbour's puzzle and nothing names the one that moved. So each tab
// remembers the puzzle address it last left WITHIN the same spreadsheet, for a short while.

// How long a left address is good for. The push follows the deletion within a second or two;
// someone who clicked away from the puzzle's tab inside this window and then sees it move is
// taken back to it, which is the one wrong case this trades for.
export const LEFT_WINDOW_MS = 10000;

// What to remember when a tab's page changes: the puzzle address it just left, or null. Only
// a puzzle's own sheet tab (as tabsOfPuzzles), and only for a change of tab inside the same
// spreadsheet: leaving for another file or site is the person's own doing.
export function leftAddress(entry, nowParsed, at) {
  if (!entry || entry.page || entry.drawer || entry.hunt_sheet === true) return null;
  if (!entry.spreadsheetId || entry.id == null || !nowParsed) return null;
  if (nowParsed.spreadsheetId !== entry.spreadsheetId) return null;
  if ((nowParsed.gid ?? null) === (entry.gid ?? null)) return null;
  return { spreadsheetId: entry.spreadsheetId, gid: entry.gid ?? null, id: entry.id, at };
}

// The old addresses to ask about for a `sheet_moved` push: [tabId, {spreadsheetId, gid}] for
// each tab registered to one of the puzzles, and each tab that left one of them inside the
// window. A tab is listed once; its registered address wins.
export function movedAddresses({ entries, left, puzzleIds, now, windowMs = LEFT_WINDOW_MS }) {
  const ids = new Set(Array.isArray(puzzleIds) ? puzzleIds : []);
  const out = new Map();
  for (const tabId of tabsOfPuzzles(entries, puzzleIds)) {
    const e = entries.find(([id]) => id === tabId)[1];
    out.set(tabId, { spreadsheetId: e.spreadsheetId, gid: e.gid ?? null });
  }
  for (const [tabId, l] of left) {
    if (out.has(tabId) || !l || !ids.has(l.id)) continue;
    if (!(now - l.at >= 0 && now - l.at <= windowMs)) continue;
    out.set(tabId, { spreadsheetId: l.spreadsheetId, gid: l.gid ?? null });
  }
  return [...out];
}

// As movedTarget, for an address asked about after a push: the tab need only still be in
// the SAME SPREADSHEET as the address (Sheets may already have hopped it to another tab).
export function movedTargetAfterHop({ res, asked, currentUrl }) {
  if (!res || res.moved !== true || typeof res.moved_to !== "string") return null;
  const target = parseSheetUrl(res.moved_to);
  const now = parseSheetUrl(currentUrl ?? "");
  if (!target || !now || !asked) return null;
  if (now.spreadsheetId !== asked.spreadsheetId) return null;
  if (target.spreadsheetId === now.spreadsheetId && (target.gid ?? null) === (now.gid ?? null)) return null;
  return res.moved_to;
}
