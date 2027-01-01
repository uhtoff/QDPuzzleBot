import { parseSheetUrl } from "./sheetUrl.js";
import { cacheValid, huntCacheValid, shouldDeliver, loadingSnapshot } from "./panelState.js";

// Called synchronously when a tab reports a URL, before any await. If the URL is a
// sheet other than the one the registry entry (or a recorded failure) is for, the
// old entry is dropped, every in-flight lookup for the tab is invalidated, and a
// "loading" snapshot goes to the panels (no reply target) before the new lookup starts.
// `failedFor` remembers the sheet a failure was recorded for, so a retry of the same
// failing URL does not flash "loading".
export function invalidateOnNavigate({ tab, registry, failures, failedFor, lookupGen, ports, peeks, post }) {
  const parsed = parseSheetUrl(tab.url ?? "");
  if (!parsed || cacheValid(registry.get(tab.id), parsed) || cacheValid(failedFor.get(tab.id), parsed)) return false;
  blankTab({ tab, registry, failures, failedFor, lookupGen, ports, peeks, post });
  return true;
}

// Drop the tab's entry, invalidate every in-flight lookup for it, and send the panels a
// "loading" snapshot (no reply target), so no composer keeps the old page's channel. A panel
// peeking at another chat (`peeks` has its port) is skipped: it is not showing this tab, and
// the refresh's own delivery skips it too, so a loading snapshot would strand it.
export function blankTab({ tab, registry, failures, failedFor, lookupGen, ports, peeks, post }) {
  lookupGen.begin(tab.id); // a pending lookup for the old page can no longer register it
  registry.delete(tab.id);
  failures.delete(tab.id);
  failedFor.delete(tab.id);
  const snap = loadingSnapshot(tab.id);
  for (const [p, windowId] of ports) if (shouldDeliver(windowId, tab) && !peeks?.has(p)) post(p, snap);
}

// Is the tab's registry entry already the answer for what a granted hunt-site page resolved
// to (resolvePage's target, a general target's hunt chat, or the remembered sheet)? Anything else,
// "none" included, is not.
export function pageEntryValid(entry, { target, source, remembered }) {
  if (!entry) return false;
  if (target?.general) return huntCacheValid(entry, target.huntUid);
  if (target?.groupId) return entry.keyedGroup === target.groupId;
  if (target) {
    const parsed = target.sheetUrl ? parseSheetUrl(target.sheetUrl) : null;
    return parsed ? cacheValid(entry, parsed, true) : entry.keyed === target.puzzleId;
  }
  if (source === "remembered") return cacheValid(entry, remembered, true);
  return false;
}
