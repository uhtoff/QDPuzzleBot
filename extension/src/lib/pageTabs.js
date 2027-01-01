// Hunt puzzle pages the extension opened itself (Open puzzle as a tab group),
// remembered by tab id with the puzzle's sheet. Without host access the
// extension cannot read a hunt page's URL, so this record is the only way
// Close solved can tell which page belongs to which puzzle. The record also keeps the URL the
// page was opened with (null for a 1.4.x entry), so on a granted hunt site Close solved can tell
// whether the tab is still that page. A page linked to a group, or to a puzzle with no sheet, has no
// sheet to remember (null): its `target` ({huntUid, groupId} or {huntUid, puzzleId}) says whose chat it shows.

const sheetKey = (spreadsheetId, gid) => `${spreadsheetId}#${gid ?? ""}`;

const record = (sheet, url, target) => ({
  spreadsheetId: sheet?.spreadsheetId ?? null, gid: sheet?.gid ?? null, url: url ?? null, ...(target ? { target: { ...target } } : {}),
});

// `initial` is an entries() result (restored from session storage).
export function createPageTabs(initial = []) {
  const tabs = new Map(initial.map(([tabId, s]) => [tabId, record(s, s.url, s.target)]));
  return {
    add(tabId, sheet, url = null, target = null) {
      tabs.set(tabId, record(sheet, url, target));
    },
    get(tabId) {
      const s = tabs.get(tabId);
      return s ? { ...s } : null;
    },
    remove: (tabId) => tabs.delete(tabId),
    replace(oldId, newId) {
      const s = tabs.get(oldId);
      if (!s) return false;
      tabs.delete(oldId);
      tabs.set(newId, s);
      return true;
    },
    entries: () => [...tabs.entries()].map(([id, s]) => [id, { ...s }]),
    // Each remembered sheet once, so Close solved asks the server once per puzzle.
    sheets() {
      const seen = new Map();
      for (const s of tabs.values()) if (s.spreadsheetId) seen.set(sheetKey(s.spreadsheetId, s.gid), { spreadsheetId: s.spreadsheetId, gid: s.gid });
      return [...seen.values()];
    },
  };
}

// The tab ids remembered for one sheet.
export function pageTabsFor(entries, spreadsheetId, gid) {
  const key = sheetKey(spreadsheetId, gid);
  return entries.filter(([, s]) => sheetKey(s.spreadsheetId, s.gid) === key).map(([id]) => id);
}
