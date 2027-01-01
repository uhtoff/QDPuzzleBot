// Page-key tokeniser and matcher. Pure: no chrome.* and no network. The tokeniser is pinned to the server's
// bot/core/page_match.py url_tokens by test/fixtures/url-token-vectors.json.
import { huntLabel } from "./linkPicker.js";
import { parseSheetUrl } from "./sheetUrl.js";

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

// Lowercase, NFKD, ascii only, split on non-alphanumerics: how URLs (and puzzle names) are tokenised.
function textTokens(text) {
  return String(text ?? "")
    .normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase()
    .split(/[^a-z0-9]+/).filter(Boolean);
}

export function urlTokens(url) {
  const u = parse(url);
  if (!u) return [];
  return textTokens(pctDecode(u.pathname + u.search));
}

// The tokens of `url`'s id positions: its last non-empty path segment less any file extension, plus
// its query values (not their names). A puzzle's code sits there ("…_fzghg.pdf", "?id=FZGHG"); a
// folder, a year or an extension elsewhere in the path does not.
export function idTokens(url) {
  const u = parse(url);
  if (!u) return [];
  const last = pctDecode(u.pathname).split("/").filter(Boolean).pop() ?? "";
  return [...textTokens(last.replace(/\.[^.]*$/, "")), ...[...u.searchParams.values()].flatMap((v) => textTokens(v))];
}

// The last non-empty path segment, decoded and lowercased ("" when there is none). GPH serves a
// puzzle at /puzzles/<slug> and its answer page at /solve/<slug>: the segment is what they share.
export function lastSegment(url) {
  const u = parse(url);
  if (!u) return "";
  return (pctDecode(u.pathname).split("/").filter(Boolean).pop() ?? "").toLowerCase();
}

// Segments that name a site's furniture or a counter, not a puzzle (bot/core/page_match.py's
// GENERIC_URL_WORDS, by stem): "index.php" serves every puzzle of a query-string site, and
// "/rounds/3" is not "/puzzles/3".
const GENERIC_SEGMENTS = new Set(["html", "index", "showpuzzle", "puzzle", "puzzles", "solution",
  "solutions", "hunt", "page", "view", "show", "print", "solve"]);

// lastSegment when it can identify a puzzle: no query string (the query is then what identifies
// the page), not all digits, and not a generic stem. Else "".
function slugOf(url) {
  const u = parse(url);
  const seg = u && !u.search ? lastSegment(url) : "";
  const stem = seg.replace(/\.[^.]*$/, "");
  return seg && !/^[0-9]+$/.test(stem) && !GENERIC_SEGMENTS.has(stem) ? seg : "";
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

// Does some hunt in the key table list `url`'s site (granted or not)?
export function huntSiteListed(table, url) {
  const site = siteOf(url);
  return !!site && (table?.hunts || []).some((h) => (h.sites || []).includes(site));
}

// The hunt site of `url` when some hunt in the key table lists it and the extension may read it,
// else null. Only then does the panel match pages on it; anywhere else behaves as 1.4.1.
export function grantedHuntSite(table, url, origins) {
  return huntSiteListed(table, url) && isSiteGranted(siteOf(url), origins) ? siteOf(url) : null;
}

// The uid of the hunt holding a puzzle whose sheet is on `spreadsheetId`, else null.
export function huntOfSheet(table, spreadsheetId) {
  if (!spreadsheetId) return null;
  for (const h of table?.hunts || []) {
    if ((h.puzzles || []).some((p) => p.sheet_url && parseSheetUrl(p.sheet_url)?.spreadsheetId === spreadsheetId)) return h.uid;
  }
  return null;
}

// Is a chat of `otherHunt` kept off the page at `url` by the current hunt `hunt`? On the
// current hunt's own site only that hunt's chat shows: not a page remembered for another hunt's puzzle,
// nor "Show its chat here" naming one. Nothing is forgotten; it shows again once its hunt is current.
// An unknown hunt (`otherHunt` null), no current hunt, or a site the current hunt does not list hides nothing.
export function hiddenByHunt(table, hunt, otherHunt, url) {
  if (!hunt || !otherHunt || otherHunt === hunt) return false;
  const site = siteOf(url);
  return !!site && (table?.hunts || []).some((h) => h.uid === hunt && (h.sites || []).includes(site));
}

// The target as it should be looked up: a sheet link that several puzzles in the table share (no
// tab of their own yet, or a mini and its minimeta) names no one puzzle, so the by-sheet lookup could
// answer with another's chat, and a cached entry for that sheet could pass for this puzzle's. Such a
// target drops its sheet and is looked up (and its cached entry checked) by the puzzle's id.
export function targetForLookup(table, target) {
  if (!target || target.general || !target.sheetUrl || typeof target.puzzleId !== "number") return target;
  const mine = parseSheetUrl(target.sheetUrl);
  if (!mine) return target;
  const same = (u) => {
    const p = u ? parseSheetUrl(u) : null;
    return !!p && p.spreadsheetId === mine.spreadsheetId && p.gid === mine.gid;
  };
  const holders = (table?.hunts || []).flatMap((h) => h.puzzles || []).filter((p) => same(p.sheet_url));
  return holders.length > 1 ? { ...target, sheetUrl: null } : target;
}

// What a page on a granted hunt site shows, in precedence order:
//   1. the page is exactly a puzzle's stored link (`match.kind` "exact"): that puzzle, even over an
//      override, since the URL IS that puzzle's link. Not when several hunts hold the link and only the
//      current hunt picked one (`match.narrowed`): the URL is no one puzzle's link, and an
//      override the solver set there (finding 20: General, offered on the ambiguous page) stands;
//   2. the tab's override for this page (a puzzle, a group, or `general: true` for the hunt's general chat);
//   3. the group whose own page it is ("group_page"), even when it is a puzzle's stored link too: matchPage
//      then never says "exact" (user, 2026-12-31). Its chat is the group's general chat;
//   4. the page's key match (a group's shows its target puzzle), or its last-segment match;
//   5. the tab's remembered sheet (`target` null: the caller looks up what it remembers), only while the tab
//      is on the page it was opened or linked with (`remembered.url`; a 1.4.x entry without one, or a
//      link made while the address was unreadable (""), applies on any page whose match is none or ambiguous);
//   6. nothing, offering the picker only when the match was ambiguous.
export function resolvePage({ override, match, remembered, url = "" }) {
  const puzzleTarget = (m) => ({ huntUid: m.huntUid, puzzleId: m.puzzle.id, sheetUrl: m.puzzle.sheet_url ?? null });
  if (match?.kind === "exact" && match.puzzle && !(override && match.narrowed)) return { source: "exact", target: puzzleTarget(match), offerPicker: false };
  if (override) {
    const target = override.general ? { huntUid: override.huntUid, general: true }
      : override.groupId ? { huntUid: override.huntUid, groupId: override.groupId }
      : { huntUid: override.huntUid, puzzleId: override.puzzleId, sheetUrl: override.sheetUrl };
    return { source: "override", target, offerPicker: false };
  }
  if (match?.kind === "group_page") return { source: "group", target: { huntUid: match.huntUid, groupId: match.group.id }, offerPicker: false };
  if (["puzzle", "group", "segment"].includes(match?.kind) && match.puzzle) return { source: "key", target: puzzleTarget(match), offerPicker: false };
  if (remembered && (!remembered.url || normalisePageUrl(remembered.url) === normalisePageUrl(url))) {
    return { source: "remembered", target: null, offerPicker: false };
  }
  return { source: "none", target: null, offerPicker: match?.kind === "ambiguous" };
}

const NONE = { kind: "none", huntUid: null, puzzle: null, group: null, key: null };


// What `url` is in the key table: "group_page" (normalisePageUrl-equal to a group's own link; `puzzle`
// null), else "exact" (equal to a puzzle's stored link), else
// "puzzle" or "group" by key, else "segment": the page's last path segment is the last segment of
// exactly one of the hunt's stored links on this site (a GPH /solve/<slug> page for /puzzles/<slug>;
// see slugOf for the segments that never count, and a segment several links share names none; Close
// solved takes it as the puzzle's own page, judgeTab). "ambiguous" when several hits
// remain, else "none". Keys come only from hand-set links; the segment also works for guessed ones. `hunt` (the
// current hunt, or the hunt Close solved was pressed for) comes first: when it lists the page's site,
// only its hits count, so its key match beats another hunt's exact link, and a page it does not know
// shows nothing sooner than another team's chat. A hunt on some other site leaves the page to the
// hunts that do list it. That only changes anything for someone seeing several teams' copies of a site.
// `narrowed: true` when the single hit is only single because other hunts' hits of its kind were dropped.
export function matchPage(table, url, { hunt = null } = {}) {
  const site = siteOf(url);
  if (!site) return { ...NONE };
  const page = normalisePageUrl(url);
  const tokens = urlTokens(url);
  const segment = slugOf(url);
  const hunts = (table?.hunts || []).filter((h) => (h.sites || []).includes(site));
  const groupPageHits = [];
  const exactHits = [];
  const puzzleHits = [];
  const groupHits = [];
  const segmentHits = [];
  for (const h of hunts) {
    if (segment) {
      const holders = (h.puzzles || []).filter((p) => p.url && siteOf(p.url) === site && slugOf(p.url) === segment);
      if (holders.length === 1) segmentHits.push({ huntUid: h.uid, puzzle: holders[0], key: null });
    }
    for (const p of h.puzzles || []) {
      if (normalisePageUrl(p.url) === page) exactHits.push({ huntUid: h.uid, puzzle: p, key: null });
      const key = tokens.find((t) => (p.keys || []).includes(t));
      if (key) puzzleHits.push({ huntUid: h.uid, puzzle: p, key });
    }
    for (const g of h.groups || []) {
      if (g.url && normalisePageUrl(g.url) === page) groupPageHits.push({ huntUid: h.uid, puzzle: null, group: g, key: null });
      const target = (h.puzzles || []).find((p) => p.id === g.target_puzzle_id);
      if (!target) continue;
      const key = tokens.find((t) => (g.keys || []).includes(t));
      if (key) groupHits.push({ huntUid: h.uid, puzzle: target, group: g, key });
    }
  }
  const ambiguous = (hits) => ({ ...NONE, kind: "ambiguous", huntUid: new Set(hits.map((x) => x.huntUid)).size === 1 ? hits[0].huntUid : null });
  const mine = (x) => x.huntUid === hunt;
  const own = !!hunt && hunts.some((h) => h.uid === hunt);
  for (const [kind, all] of [["group_page", groupPageHits], ["exact", exactHits], ["puzzle", puzzleHits], ["group", groupHits], ["segment", segmentHits]]) {
    if (!all.length) continue;
    const hits = own ? all.filter(mine) : all;
    if (!hits.length) continue;
    if (hits.length > 1) return ambiguous(hits);
    const h = hits[0];
    return { kind, huntUid: h.huntUid, puzzle: h.puzzle, group: h.group ?? null, key: h.key, ...(hits.length < all.length ? { narrowed: true } : {}) };
  }
  return { ...NONE };
}

// The one thing in the key table stored with exactly this link, out of `rowsOf(hunt)`, or null. Unlike matchPage
// it needs no grant and no listed site, so it also answers for a page the extension only knows the
// address of. The current hunt decides as in matchPage.
function storedWith(table, url, hunt, rowsOf) {
  const page = normalisePageUrl(url);
  if (!page) return null;
  const hunts = table?.hunts || [];
  const hits = hunts.flatMap((h) => rowsOf(h).filter((x) => x.url && normalisePageUrl(x.url) === page).map((row) => ({ huntUid: h.uid, row })));
  const own = hits.filter((x) => x.huntUid === hunt);
  const listed = hunts.some((h) => h.uid === hunt && (h.sites || []).includes(siteOf(url)));
  const left = own.length || listed ? own : hits;
  return left.length === 1 ? left[0] : null;
}

// The group whose own page `url` is, as a lookup target with its name, or null.
export function groupPageOf(table, url, hunt = null) {
  const hit = storedWith(table, url, hunt, (h) => h.groups || []);
  return hit && { huntUid: hit.huntUid, groupId: hit.row.id, name: hit.row.name };
}

// What the page is linked to: the group whose page it is, else the puzzle whose stored link it is, with its
// name and hunt. A match by words or an id is not a link.
export function linkedTo(table, url, hunt = null) {
  const group = groupPageOf(table, url, hunt);
  if (group) return group;
  const hit = storedWith(table, url, hunt, (h) => h.puzzles || []);
  return hit && { name: hit.row.name, huntUid: hit.huntUid, puzzleId: hit.row.id, sheetUrl: hit.row.sheet_url ?? null };
}

// The table with a link the solver just saved written in (`url` "" : just removed), so the page shows it
// at once and keeps showing it until a table loaded after the save replaces this one. One of
// `puzzleId`/`groupId` is the one linked; the `clear*Ids` are those a move took the address from.
// One the table does not hold yet is added (`name`, `sheetUrl`).
export function applyLink(table, { huntUid, puzzleId = null, groupId = null, url, clearPuzzleIds = [], clearGroupIds = [], name = "", sheetUrl = null }) {
  const write = (rows, id, cleared, fresh) => {
    const out = (rows || []).map((r) => (r.id === id ? { ...r, url } : cleared.includes(r.id) ? { ...r, url: "" } : r));
    return id === null || out.some((r) => r.id === id) ? out : [...out, { id, name, url, ...fresh, keys: [] }];
  };
  return { ...table, hunts: (table?.hunts || []).map((h) => (h.uid !== huntUid ? h : {
    ...h,
    puzzles: write(h.puzzles, puzzleId, clearPuzzleIds, { sheet_url: sheetUrl, solved: false }),
    groups: write(h.groups, groupId, clearGroupIds, { target_puzzle_id: null }),
  })) };
}

export function matchedForLog(match) {
  const out = { kind: match.kind };
  if (match.puzzle) out.puzzle_id = match.puzzle.id;
  if (match.group) out.group_id = match.group.id;
  if (match.key) out.key = match.key;
  if (match.narrowed) out.narrowed = true; // single only by the hunt: the picker treats it as ambiguous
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
export function pressContext(table, url, origins, dismissed, linkUrl = null, hunt = null) {
  const page = linkUrl ?? url;
  const granted = grantedHuntSite(table, page, origins) !== null;
  return {
    granted,
    // `hunt`: the current hunt, as refreshTab passes it, so the picker sees the panel's match.
    matched: granted ? matchedForLog(matchPage(table, page, { hunt })) : null,
    grantSite: grantOfferFor(table, url, origins, dismissed),
  };
}

// What a tab's page is for Close solved: null off a granted hunt site (1.4.1's rule applies),
// and on the dashboard's own origin (`dashboardOrigin`), which is never a hunt site;
// else the puzzle it shows, by the tab's override for this page, then its exact stored link or key
// match. A group, ambiguous or unmatched page names no puzzle, nor does a general (hunt chat)
// override. A group's own page (`group: true`) never does, even where the solver chose a puzzle's chat.
// Elsewhere `override` says the solver chose it by hand: a page the solver said is something else
// is kept, so a hand override is still weighed first here even where an exact link shows.
// `hunt`: decides between several hunts' hits (matchPage).
// `key`: the key that matched (null on an exact link). `idKey`: any of the named puzzle's keys that is
// not a word of the puzzle's own name (a code like "fzghg", not "leads") and sits in an id position
// (idTokens) of both the page and the puzzle's stored link, else null; such a page is that puzzle's own
// (its HTML or solution page), so Close solved may close it (finding 16).
export function judgeTab(tab, { table, origins, override, dashboardOrigin, hunt = null }) {
  if (dashboardOrigin && parse(tab.url)?.origin === dashboardOrigin) return null;
  if (grantedHuntSite(table, tab.url, origins) === null) return null;
  const m = matchPage(table, tab.url, { hunt });
  if (m.kind === "group_page") return { puzzleId: null, override: false, key: null, idKey: null, group: true };
  if (override) return { puzzleId: override.general ? null : (override.puzzleId ?? null), override: true, key: null, idKey: null };
  // A segment match is its puzzle's own page by construction: the shared segment is the id position of
  // both the page and the stored link (a GPH /solve/<slug>), so Close solved closes it (user, 2026-12-07).
  if (m.kind === "segment") return { puzzleId: m.puzzle.id, override: false, key: null, idKey: lastSegment(tab.url) };
  if (m.kind !== "puzzle" && m.kind !== "exact") return { puzzleId: null, override: false, key: null, idKey: null };
  const nameWords = new Set(textTokens(m.puzzle.name));
  const keys = m.puzzle.keys || [];
  const storedIds = new Set(m.puzzle.url ? idTokens(m.puzzle.url) : []);
  const idKey = idTokens(tab.url).find((t) => keys.includes(t) && !nameWords.has(t) && storedIds.has(t))
    ?? (m.kind === "puzzle" ? ownSlug(table, m, tab.url) : null);
  return { puzzleId: m.puzzle.id, override: false, key: m.key ?? null, idKey };
}

// The page's last segment when it is the matched puzzle's own slug (its stored link's, and no other
// link's in that hunt), else null. A key match beats a segment match, so without this a GPH
// /solve/<slug> whose slug words are also the puzzle's keys (hand-set links key name words) got no
// id key, and Close solved kept it open (review 2026-12-08).
function ownSlug(table, m, url) {
  const seg = slugOf(url);
  if (!seg || !m.puzzle.url || siteOf(m.puzzle.url) !== siteOf(url) || slugOf(m.puzzle.url) !== seg) return null;
  const hunt = (table?.hunts || []).find((h) => h.uid === m.huntUid);
  const holders = (hunt?.puzzles || []).filter((p) => p.url && siteOf(p.url) === siteOf(url) && slugOf(p.url) === seg);
  return holders.length === 1 ? lastSegment(url) : null;
}

// Does `override` name the puzzle whose sheet is `sheet` ({spreadsheetId, gid})? By its own sheet link,
// else by its puzzle's sheet in the key table. A general (hunt chat) override names no puzzle.
export function overrideNamesSheet(table, override, sheet) {
  if (!override || override.general || !sheet) return false;
  const same = (u) => {
    const p = u ? parseSheetUrl(u) : null;
    return !!p && p.spreadsheetId === sheet.spreadsheetId && (p.gid ?? null) === (sheet.gid ?? null);
  };
  if (same(override.sheetUrl)) return true;
  return (table?.hunts || []).some((h) => (h.puzzles || []).some((p) => p.id === override.puzzleId && same(p.sheet_url)));
}
