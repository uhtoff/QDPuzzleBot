import { isNewArrival } from "./actions.js";

// The `chrome.tabs.onUpdated` handler: re-looks up a tab that reports a URL or finishes
// loading, and queues the duplicate folds for a new tab (see createArrivals).
//
// A sheet tab is a fold candidate only if it is new: its first real page was claimed
// from `arrivals` (created in the last 30 s) no more than `windowMs` ago, and it has not
// already been queued. A long-open tab whose registry entry went missing (a failed
// lookup, or a second event racing the first) is never folded when a later lookup
// lands. The candidacy outlives the first page's own lookup because Sheets rewrites the
// URL as it loads (`#gid=0`), which supersedes that lookup.
//
// Returns the handler; `handler.removed(tabId)` forgets a closed tab. Each call returns
// the lookup's promise (or undefined when the event needs none), for tests.
export function createTabUpdateHandler({
  arrivals,
  ready,
  registry,
  refreshTab,
  queueBoardReuse,
  queueReuse,
  now = Date.now,
  windowMs = 30000,
}) {
  const candidates = new Map(); // tabId -> when its first page was claimed
  const isCandidate = (tabId) => {
    const at = candidates.get(tabId);
    if (at === undefined) return false;
    if (now() - at <= windowMs) return true;
    candidates.delete(tabId);
    return false;
  };
  const handler = (tabId, info, tab) => {
    // Before any await, so the first page is claimed in event order. The claim covers
    // every first page, board or sheet.
    if (info.url && arrivals.arrived(tabId, info.url, now())) {
      candidates.set(tabId, now());
      queueBoardReuse(tabId);
    }
    if (!(info.url || info.status === "complete")) return undefined;
    return (async () => {
      await ready;
      const before = registry.get(tabId)?.spreadsheetId;
      await refreshTab(tab);
      // Only a new tab arriving at a spreadsheet is a duplicate candidate, not a reload or in-file navigation.
      if (isNewArrival(before, registry.get(tabId)?.spreadsheetId) && isCandidate(tabId)) {
        candidates.delete(tabId);
        queueReuse(tabId);
      }
    })();
  };
  handler.removed = (tabId) => void candidates.delete(tabId);
  return handler;
}
