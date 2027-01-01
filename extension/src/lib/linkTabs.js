// Which tab a panel header link (sheet or Discord) should land in, so a click reuses an open
// tab rather than piling up new ones. The puzzle page goes through background.openPage, the
// dashboard's own path for it. Pure: the caller does the tab calls.

import { parseSheetUrl } from "./sheetUrl.js";

export const DISCORD_ORIGINS = ["https://discord.com/*"];

const sameWindowFirst = (tabs, windowId) => [...tabs.filter((t) => t.windowId === windowId), ...tabs.filter((t) => t.windowId !== windowId)];

function discordPath(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && u.hostname === "discord.com" ? u.pathname.replace(/\/+$/, "") : null;
  } catch {
    return null;
  }
}

/**
 * What to do for a `kind` ("sheet" | "hunt_sheet" | "discord") link to `url`, given the open `tabs`
 * (`{id, windowId, url}`; a url the extension may not read is undefined) and the
 * panel's `active` tab:
 * - `{action: "stay"}` the active tab already shows it
 * - `{action: "focus", tab}` another tab already shows it
 * - `{action: "navigate", tab}` a Discord tab on another channel: send it there
 * - `{action: "create"}` nothing to reuse
 * A sheet is the same when its spreadsheet and gid match (no gid: the spreadsheet alone, as
 * in files mode; the hunt's Reference link always has one); a sheet tab on another gid is another puzzle's and is left alone. Tabs in
 * the panel's window are preferred.
 */
export function pickLinkTab(kind, url, tabs, active) {
  const windowId = active?.windowId;
  const ordered = sameWindowFirst(tabs.filter((t) => typeof t.url === "string"), windowId);
  let same;
  let other = () => null;
  if (kind === "sheet" || kind === "hunt_sheet") {
    const want = parseSheetUrl(url);
    if (!want) return { action: "create" };
    same = (t) => {
      const got = parseSheetUrl(t.url);
      return !!got && got.spreadsheetId === want.spreadsheetId && (want.gid === null || got.gid === want.gid);
    };
  } else if (kind === "discord") {
    const want = discordPath(url);
    if (!want) return { action: "create" };
    same = (t) => discordPath(t.url) === want;
    other = () => ordered.find((t) => discordPath(t.url)?.startsWith("/channels/")) ?? null;
  } else return { action: "create" };
  if (active && typeof active.url === "string" && same(active)) return { action: "stay" };
  const hit = ordered.find((t) => t.id !== active?.id && same(t));
  if (hit) return { action: "focus", tab: hit };
  const steer = other();
  return steer ? { action: "navigate", tab: steer } : { action: "create" };
}
