// A press (toolbar, shortcut, right-click) asks the panel to link a page to a puzzle.

// "none" for a sheet or dashboard board (nothing to link), "relink" for a page the
// extension already remembers, else "picker". An unreadable url is a picker too: the
// panel shows the notice when the route says bad_url.
export function classifyPress({ isSheet, isBoard, pageTab }) {
  if (isSheet || isBoard) return "none";
  return pageTab ? "relink" : "picker";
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

// One pending request per window (latest wins), handed over when its panel connects.
export function createLinkRequests() {
  const pending = new Map();
  return {
    put(windowId, req) {
      pending.set(windowId, req);
    },
    take(windowId) {
      const r = pending.get(windowId) ?? null;
      pending.delete(windowId);
      return r;
    },
  };
}
