// Page-key tokeniser and matcher. Pure: no chrome.* and no network. The tokeniser is pinned to the server's
// bot/core/page_match.py url_tokens by test/fixtures/url-token-vectors.json.
import { huntLabel } from "./linkPicker.js";

export const PAGE_KEYS_PATH = "/api/page-keys";
export const PAGE_FEEDBACK_PATH = "/api/page-feedback";

// %XX -> that byte; any other character -> its UTF-8 bytes; then decode non-fatally.
function pctDecode(s) {
  const bytes = [];
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "%" && /^[0-9a-fA-F]{2}$/.test(s.slice(i + 1, i + 3))) { bytes.push(parseInt(s.slice(i + 1, i + 3), 16)); i += 2; }
    else { const cp = s.codePointAt(i); bytes.push(...new TextEncoder().encode(String.fromCodePoint(cp))); if (cp > 0xffff) i++; }
  }
  return new TextDecoder().decode(new Uint8Array(bytes));
}

function parse(url) {
  try { return new URL(url); } catch { return null; }
}

export function urlTokens(url) {
  const u = parse(url);
  if (!u) return [];
  return pctDecode(u.pathname + u.search)
    .normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase()
    .split(/[^a-z0-9]+/).filter(Boolean);
}

// Hostname only: a non-default port or an IDN host may not compare equal to the server's host_of,
// so such a page simply never matches (fails harmlessly, as an ungranted site).
export function siteOf(url) {
  const u = parse(url);
  if (!u || u.protocol !== "https:") return "";
  return u.hostname.toLowerCase().replace(/^www\./, "");
}

export function normalisePageUrl(url) {
  const u = parse(url);
  if (!u) return "";
  return u.origin + u.pathname.replace(/\/+$/, "") + u.search;
}

export function siteOrigin(site) {
  return `https://*.${site}/*`;
}

const BROAD = ["https://*/*", "*://*/*", "<all_urls>"];

// The granted pattern, other than the site's own, that lets the extension read `site`, or null:
// a broad grant, then a parent domain's `https://*.D/*` (D is the site or a parent of it), then the
// exact host's `https://site/*`.
function otherGrant(site, origins) {
  const have = origins || [];
  const broad = BROAD.find((o) => have.includes(o));
  if (broad) return { kind: "broad", origin: broad };
  for (const o of have) {
    if (o === siteOrigin(site)) continue;
    const m = /^https:\/\/\*\.([^/*]+)\/\*$/.exec(o);
    if (m && (site === m[1] || site.endsWith("." + m[1]))) return { kind: "parent", origin: o, domain: m[1] };
  }
  const exact = `https://${site}/*`;
  return have.includes(exact) ? { kind: "exact", origin: exact } : null;
}

export function isSiteGranted(site, origins) {
  return (origins || []).includes(siteOrigin(site)) || otherGrant(site, origins) !== null;
}

// The hunt site of `url` when some hunt in the key table lists it and the extension may read it,
// else null. Only then does the panel match pages on it; anywhere else behaves as 1.4.1.
export function grantedHuntSite(table, url, origins) {
  const site = siteOf(url);
  if (!site) return null;
  const listed = (table?.hunts || []).some((h) => (h.sites || []).includes(site));
  return listed && isSiteGranted(site, origins) ? site : null;
}

// What a page on a granted hunt site shows, in precedence order: the tab's override for this page,
// then the page's key match (a group's shows its target puzzle), then the tab's remembered sheet
// when the match is none or ambiguous (`target` null: the caller looks up that sheet), else nothing,
// offering the picker only when the match was ambiguous.
export function resolvePage({ override, match, remembered }) {
  if (override) return { source: "override", target: { ...override }, offerPicker: false };
  if ((match?.kind === "puzzle" || match?.kind === "group") && match.puzzle) {
    return { source: "key", target: { huntUid: match.huntUid, puzzleId: match.puzzle.id, sheetUrl: match.puzzle.sheet_url ?? null }, offerPicker: false };
  }
  if (remembered) return { source: "remembered", target: null, offerPicker: false };
  return { source: "none", target: null, offerPicker: match?.kind === "ambiguous" };
}

const NONE = { kind: "none", huntUid: null, puzzle: null, group: null, key: null };

export function matchPage(table, url) {
  const site = siteOf(url);
  if (!site) return { ...NONE };
  const tokens = urlTokens(url);
  const hunts = (table?.hunts || []).filter((h) => (h.sites || []).includes(site));
  const puzzleHits = [];
  const groupHits = [];
  for (const h of hunts) {
    for (const p of h.puzzles || []) {
      const key = tokens.find((t) => (p.keys || []).includes(t));
      if (key) puzzleHits.push({ huntUid: h.uid, puzzle: p, key });
    }
    for (const g of h.groups || []) {
      const target = (h.puzzles || []).find((p) => p.id === g.target_puzzle_id);
      if (!target) continue;
      const key = tokens.find((t) => (g.keys || []).includes(t));
      if (key) groupHits.push({ huntUid: h.uid, puzzle: target, group: g, key });
    }
  }
  const ambiguous = (hits) => ({ ...NONE, kind: "ambiguous", huntUid: new Set(hits.map((x) => x.huntUid)).size === 1 ? hits[0].huntUid : null });
  if (puzzleHits.length > 1) return ambiguous(puzzleHits);
  if (puzzleHits.length === 1) { const h = puzzleHits[0]; return { kind: "puzzle", huntUid: h.huntUid, puzzle: h.puzzle, group: null, key: h.key }; }
  if (groupHits.length > 1) return ambiguous(groupHits);
  if (groupHits.length === 1) { const h = groupHits[0]; return { kind: "group", huntUid: h.huntUid, puzzle: h.puzzle, group: h.group, key: h.key }; }
  return { ...NONE };
}

export function matchedForLog(match) {
  const out = { kind: match.kind };
  if (match.puzzle) out.puzzle_id = match.puzzle.id;
  if (match.group) out.group_id = match.group.id;
  if (match.key) out.key = match.key;
  return out;
}

export function huntSiteRows(table, origins) {
  const bySite = new Map();
  for (const h of table?.hunts || []) {
    for (const site of h.sites || []) {
      if (!bySite.has(site)) bySite.set(site, []);
      bySite.get(site).push(huntLabel(h));
    }
  }
  // `viaWildcard`: allowed only by a grant other than the site's own pattern (a broad grant like
  // https://*/*, a parent domain's https://*.D/*, or the exact host), which removing the site's own
  // pattern cannot take back, so Options offers no Remove for it and shows `allowedVia` instead.
  return [...bySite.keys()].sort().map((site) => {
    const granted = isSiteGranted(site, origins);
    const own = (origins || []).includes(siteOrigin(site));
    const other = granted && !own ? otherGrant(site, origins) : null;
    const allowedVia = !other ? null
      : other.kind === "broad" ? "Allowed (all sites)"
      : other.kind === "parent" ? `Allowed via *.${other.domain}`
      : `Allowed via ${other.origin}`;
    return { site, hunts: bySite.get(site), granted, viaWildcard: other !== null, allowedVia };
  });
}

// The key table after a /api/page-keys answer. Pure: `res` is the api helper's result. An older
// dashboard (404/405) has no table, so it is an empty one; auth and other failures keep `previous`.
export function keyTableUpdate(res, previous) {
  if (Array.isArray(res?.hunts)) return { hunts: res.hunts };
  if (res?.status === 404 || res?.status === 405) return { hunts: [] };
  return previous;
}

// Debounced refresh: a burst of board changes collapses into one refresh() `delayMs` after the
// last one. Any hunt's change counts, one the table does not hold yet included: a hunt newly
// created, or newly visible to the solver, only joins the table through such a refresh.
export function createKeyRefresher({ delayMs = 5000, refresh }) {
  let timer = null;
  return {
    changed() {
      clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        refresh();
      }, delayMs);
    },
    cancel() {
      clearTimeout(timer);
      timer = null;
    },
  };
}

// The hunt site to offer a grant for on `url`: some hunt lists it, the extension may not read it yet,
// and the solver has not said "Not now" to it this session. Else null.
export function grantOfferFor(table, url, origins, dismissed) {
  const site = siteOf(url);
  if (!site || dismissed?.has(site)) return null;
  const listed = (table?.hunts || []).some((h) => (h.sites || []).includes(site));
  return listed && !isSiteGranted(site, origins) ? site : null;
}

// What a press on `url` adds to its link request: whether the page is on a granted hunt site, its key
// match there (for the correction log), and the grant to offer when it is not.
// A right-clicked link (`linkUrl`) is the page being linked and logged, so the match is the
// link's; the grant offer stays the tab's (its site is the one the panel is showing).
export function pressContext(table, url, origins, dismissed, linkUrl = null) {
  const page = linkUrl ?? url;
  const granted = grantedHuntSite(table, page, origins) !== null;
  return {
    granted,
    matched: granted ? matchedForLog(matchPage(table, page)) : null,
    grantSite: grantOfferFor(table, url, origins, dismissed),
  };
}

// What a tab's page is for Close solved: null off a granted hunt site (1.4.1's rule applies),
// and on the dashboard's own origin (`dashboardOrigin`), which is never a hunt site;
// else the puzzle it shows, by the tab's override for this page, then its key match. A group,
// ambiguous or unmatched page names no puzzle. `override` says the solver chose it by hand.
export function judgeTab(tab, { table, origins, override, dashboardOrigin }) {
  if (dashboardOrigin && parse(tab.url)?.origin === dashboardOrigin) return null;
  if (grantedHuntSite(table, tab.url, origins) === null) return null;
  const m = matchPage(table, tab.url);
  return { puzzleId: override?.puzzleId ?? (m.kind === "puzzle" ? m.puzzle.id : null), override: !!override };
}
