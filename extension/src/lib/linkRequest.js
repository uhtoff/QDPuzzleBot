// A press (toolbar, shortcut, right-click) asks the panel to link a page to a puzzle or a group.

// What a press does. A right-clicked link (linkUrl) always opens the picker for that link,
// unless it is a sheet, a dashboard page or not http(s). Without one: "none" for a sheet, a
// dashboard page (a board or any other: the hunt list is no puzzle's page) or a blank/non-web tab
// (the panel just opens), "relink" for a page that is already linked (`linked`: to a puzzle or a group, by
// its stored link or by this tab being remembered for this same page), else "picker".
export function classifyPress({ url, isSheet, isBoard, isDashboard, linked, linkUrl, linkIsSheet, linkIsBoard, linkIsDashboard }) {
  if (linkUrl) return !isWebUrl(linkUrl) || linkIsSheet || linkIsBoard || linkIsDashboard ? "none" : "picker";
  if (isSheet || isBoard || isDashboard) return "none";
  if (!isWebUrl(url)) return "none";
  return linked ? "relink" : "picker";
}

export function buildRequest({ kind, tab, info = null, hintUid = null }) {
  return {
    kind,
    tabId: tab.id,
    windowId: tab.windowId,
    url: tab.url ?? "",
    title: info?.selectionText || tab.title || "",
    linkUrl: info?.linkUrl ?? null,
    hintUid: hintUid ?? null,
  };
}

// Only http(s) pages are opened for a link.
export function isWebUrl(u) {
  if (typeof u !== "string") return false;
  try {
    const p = new URL(u).protocol;
    return p === "http:" || p === "https:";
  } catch {
    return false;
  }
}

// A remembered page tab keeps showing its puzzle's chat even once activeTab makes its URL
// readable; only a sheet or a dashboard board URL overrides it. Returns the sheet or null.
export function rememberedPageSheet({ remembered, isSheet, isBoard }) {
  return remembered && !isSheet && !isBoard ? remembered : null;
}

// Does a pending request still describe `tab` (the tab it was made for, at the same readable URL)?
// An unreadable URL cannot be confirmed, so it does not fit.
export function linkRequestFits(req, tab) {
  return !!tab && tab.id === req.tabId && (tab.url ?? "") === req.url;
}

// Does this tabs.onUpdated event make the panel's open picker stale?
export function dropsLinkOnUpdate(req, tabId, info) {
  return !!req && tabId === req.tabId && (info.status === "loading" || typeof info.url === "string");
}

const MAX_AGE_MS = 60000;

// One pending request per window (latest wins), handed over when its panel connects.
// Requests older than a minute are stale; a closed tab's request is dropped.
export function createLinkRequests(now = Date.now) {
  const pending = new Map();
  return {
    put(windowId, req) {
      pending.set(windowId, { req, at: now() });
    },
    take(windowId) {
      const e = pending.get(windowId);
      pending.delete(windowId);
      return e && now() - e.at <= MAX_AGE_MS ? e.req : null;
    },
    dropTab(tabId) {
      for (const [w, e] of pending) if (e.req.tabId === tabId) pending.delete(w);
    },
    clear() {
      pending.clear();
    },
  };
}
