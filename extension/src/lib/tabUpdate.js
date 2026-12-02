import { isNewArrival } from "./actions.js";
import { parseSheetUrl } from "./sheetUrl.js";
import { normalisePageUrl } from "./pageKeys.js";
import { logUrl } from "./debugLog.js";

// The `chrome.tabs.onUpdated` handler: re-looks up a tab that reports a URL or finishes
// loading, and queues the duplicate folds for a new tab (see createArrivals).
//
// A sheet tab is a fold candidate only if it is new: its first real page was claimed
// from `arrivals` (created in the last 30 s) no more than `windowMs` ago, and it has not
// already been queued. A long-open tab whose registry entry went missing (a failed
// lookup, or a second event racing the first) is never folded when a later lookup
// lands. The candidacy outlives the first page's own lookup because Sheets rewrites the
// URL as it loads (`#gid=0`), which supersedes that lookup. The candidacy is bound to
// the first page's spreadsheet: a tab whose first page was not a sheet, or was a
// different one, never folds into the sheet it later navigates to. A tab that finishes loading a
// page with no readable address ("complete" with no URL: the browser hides an ungranted host's) is
// no longer a candidate, nor can it become one, at once: the user may have navigated it on
// (ruling R2). That includes a redirect hop that completes (Sheets' google.com/url link redirect),
// which therefore never folds: the accepted cost of R2. A hidden "loading" alone does not forfeit
// (D2): Firefox reports every new tab's initial about:blank that way, before its real page.
// The queued fold carries the sheet it was queued for, and does nothing once the tab is on
// another.
//
// A puzzle page on a granted hunt site folds the same way (finding 19b): a new tab whose first page,
// claimed as above, is a puzzle page (`pageKey(tabId)`: the normalised URL of the exact link or
// single-puzzle key match the tab now shows, else null) queues `queuePageReuse(tabId, url)`, bound
// to that URL, when the caller reports the page resolved (`handler.pageResolved(tabId)`). The same
// 30 s window and the same forfeit rule apply.
//
// `log(kind, data)` is the decision log (debugLog.js): candidacy claimed, forfeited, queued or not.
// Returns the handler; `handler.removed(tabId)` forgets a closed tab. Each call returns
// the lookup's promise (or undefined when the event needs none), for tests.
export function createTabUpdateHandler({
  arrivals,
  ready,
  registry,
  refreshTab,
  queueBoardReuse,
  queueReuse,
  pageKey = () => null,
  queuePageReuse = () => {},
  now = Date.now,
  windowMs = 30000,
  log = () => {},
}) {
  // tabId -> { at: when its first page was claimed, spreadsheetId: that page's sheet or null,
  //           page: that page's normalised URL when it is no sheet, else null }
  const candidates = new Map();
  // Why `tabId` is not a candidate for `spreadsheetId`, or null when it is.
  const notCandidate = (tabId, spreadsheetId) => {
    const c = candidates.get(tabId);
    if (c === undefined) return "not a new tab's first page";
    if (now() - c.at > windowMs) {
      candidates.delete(tabId);
      return "first page was over 30 s ago";
    }
    return c.spreadsheetId !== null && c.spreadsheetId === spreadsheetId ? null : "first page was not this sheet";
  };
  const handler = (tabId, info, tab) => {
    // Before any await, so the first page is claimed in event order. The claim covers
    // every first page, board or sheet.
    if (info.status === "complete" && !(info.url || tab?.url)) {
      // Logged only for a tab that could have folded (a candidate, or a new tab's unclaimed first page).
      if (candidates.has(tabId) || arrivals.has(tabId)) log("fold.forfeit", { tabId, reason: "an unreadable page finished loading" });
      arrivals.forfeit(tabId);
      candidates.delete(tabId);
    }
    if (info.url && arrivals.arrived(tabId, info.url, now())) {
      const spreadsheetId = parseSheetUrl(info.url)?.spreadsheetId ?? null;
      candidates.set(tabId, { at: now(), spreadsheetId, page: spreadsheetId ? null : normalisePageUrl(info.url) || null });
      log("fold.candidate", { tabId, spreadsheetId });
      queueBoardReuse(tabId);
    } else if (info.url && candidates.get(tabId)?.page && normalisePageUrl(info.url) !== candidates.get(tabId).page) {
      // A page candidate moved on from its first page: the user's navigation, never folded, even coming back.
      candidates.delete(tabId);
      log("fold.bail", { tabId, ...logUrl(info.url), reason: "moved on from its first page" });
    }
    if (!(info.url || info.status === "complete")) return undefined;
    return (async () => {
      await ready;
      const before = registry.get(tabId)?.spreadsheetId;
      await refreshTab(tab);
      // Only a new tab arriving at a spreadsheet is a duplicate candidate, not a reload or in-file navigation.
      const after = registry.get(tabId)?.spreadsheetId;
      if (!isNewArrival(before, after)) return;
      const had = candidates.has(tabId);
      const why = notCandidate(tabId, after);
      if (why) {
        if (had) log("fold.bail", { tabId, spreadsheetId: after, reason: why });
        return;
      }
      candidates.delete(tabId);
      log("fold.queued", { tabId, spreadsheetId: after });
      queueReuse(tabId, after);
    })();
  };
  // The tab's hunt-site page has just resolved (whichever refresh got there: the tab's own onUpdated
  // refresh may be superseded by another, e.g. an activation's). A puzzle page folds only for a new
  // tab whose first page it is, within the window.
  handler.pageResolved = (tabId) => {
    const page = pageKey(tabId);
    const c = candidates.get(tabId);
    if (!page || !c || c.page === null) return;
    candidates.delete(tabId); // bound to the first page: it can never become a candidate again
    const why = now() - c.at > windowMs ? "first page was over 30 s ago" : c.page !== page ? "first page was not this page" : null;
    if (why) {
      log("fold.bail", { tabId, ...logUrl(page), reason: why });
      return;
    }
    log("fold.queued", { tabId, ...logUrl(page) });
    queuePageReuse(tabId, page);
  };
  handler.removed = (tabId) => void candidates.delete(tabId);
  return handler;
}
