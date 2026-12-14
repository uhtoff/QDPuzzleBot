// Parse a Google Sheets URL into {spreadsheetId, gid}; anything else -> null.
export function parseSheetUrl(url) {
  let u;
  try {
    u = new URL(url);
  } catch {
    return null;
  }
  if (u.protocol !== "https:" || u.hostname !== "docs.google.com") return null;
  const m = u.pathname.match(/^\/spreadsheets\/d\/([^/]+)/);
  if (!m) return null;
  const hashGid = u.hash.match(/(?:^#|&)gid=(\d+)/);
  const gidStr = hashGid ? hashGid[1] : u.searchParams.get("gid");
  const gid = gidStr !== null && /^\d+$/.test(gidStr) ? Number(gidStr) : null;
  return { spreadsheetId: m[1], gid };
}

// A sheet URL's spreadsheet and gid as one key ("<spreadsheetId>#<gid>"), or null for anything
// that is not a sheet URL naming a gid. In a tabs hunt this is what a tab is showing right now.
export function sheetKeyOf(url) {
  const s = parseSheetUrl(url ?? "");
  return s && s.gid !== null ? `${s.spreadsheetId}#${s.gid}` : null;
}

// The URL to send an existing tab of the same spreadsheet to so it shows `newUrl`'s sheet
// tab, or null when nothing changes (`newUrl` names no gid, or the tab is already on it).
export function gidSwitchUrl(newUrl, currentGid) {
  const parsed = parseSheetUrl(newUrl ?? "");
  if (!parsed || parsed.gid === null) return null;
  return parsed.gid === (currentGid ?? null) ? null : newUrl;
}
