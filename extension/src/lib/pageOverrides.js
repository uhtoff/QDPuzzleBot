// Per-page overrides ("Show its chat here"): the puzzle a tab shows on one page, chosen by hand.
// Keyed by tab id plus the page's normalised URL, so an override never follows the tab to another
// page, and coming back to the page (or its trailing-slash or #fragment form) finds it again.
import { normalisePageUrl } from "./pageKeys.js";

// `general: true` (R-E): the page is the hunt's general chat, not a puzzle. `groupId`: a group's.
const copy = (t) => ({ huntUid: t.huntUid ?? null, puzzleId: t.puzzleId ?? null, sheetUrl: t.sheetUrl ?? null, ...(t.general === true ? { general: true } : {}), ...(t.groupId ? { groupId: t.groupId } : {}) });

// `initial` is an entries() result (restored from session storage): [[tabId, [[pageUrl, target], ...]], ...].
export function createPageOverrides(initial = []) {
  const tabs = new Map(initial.map(([tabId, pages]) => [tabId, new Map(pages.map(([url, t]) => [url, copy(t)]))]));
  return {
    set(tabId, url, target) {
      const key = normalisePageUrl(url);
      if (!key) return;
      if (!tabs.has(tabId)) tabs.set(tabId, new Map());
      tabs.get(tabId).set(key, copy(target));
    },
    get(tabId, url) {
      const t = tabs.get(tabId)?.get(normalisePageUrl(url));
      return t ? copy(t) : null;
    },
    // Drop one page's override (any form of its URL); true when there was one.
    delete(tabId, url) {
      const pages = tabs.get(tabId);
      if (!pages || !pages.delete(normalisePageUrl(url))) return false;
      if (!pages.size) tabs.delete(tabId);
      return true;
    },
    dropTab: (tabId) => tabs.delete(tabId),
    replace(oldId, newId) {
      const pages = tabs.get(oldId);
      if (!pages) return false;
      tabs.delete(oldId);
      tabs.set(newId, pages);
      return true;
    },
    entries: () => [...tabs.entries()].map(([id, pages]) => [id, [...pages.entries()].map(([url, t]) => [url, copy(t)])]),
  };
}
