// Pure helpers for the "This is the page for…" picker.

import { normalisePageUrl } from "./pageKeys.js";

// The page address goes in a POST body, not the query string, to keep it out of access logs.
export function pageMatchRequest({ url, title, huntUid, hintUid }) {
  const body = { url: url ?? "" };
  if (title) body.title = title;
  if (huntUid) body.hunt_uid = huntUid;
  if (hintUid) body.hint_uid = hintUid;
  return { path: "/api/page-match", body };
}

// The page-match request fields for a picker press. On a right-click link press the title belongs to
// the SOURCE page, so it is dropped: ranking on it would put the source puzzle at the top of the link's list.
export function pickerMatchFields(req) {
  const isLink = !!req.linkUrl;
  return { url: isLink ? req.linkUrl : req.url, title: isLink ? "" : req.title };
}

// "Name — Team" when the hunt carries a team; null/empty team is absent.
export function huntLabel({ name, team }) {
  return typeof team === "string" && team ? `${name} \u2014 ${team}` : name;
}

// A 409 url_changed from the link route: someone changed the stored url since the list was loaded.
export function linkConflict(res) {
  if (res?.status === 409 && res.error === "url_changed") return { currentUrl: res.current_url ?? "" };
  return null;
}

// The link route saved the link but could not write the puzzle's sheet cell (a retry with the
// same URL repairs it). Errors, and an older server that does not say, are not this notice's.
export function linkResultNotice(res) {
  if (!res || res.error || res.authRequired || res.sheet_updated !== false) return null;
  return "Linked. The puzzle's sheet still shows the old link \u2014 choose it again to update the sheet.";
}

const fold = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

// Case/accent-insensitive substring on name; order preserved.
export function filterPuzzles(puzzles, query) {
  const q = fold(query).trim();
  if (!q) return puzzles;
  return puzzles.filter((p) => fold(p.name).includes(q));
}

// A hand-set url is only replaced after a confirmation; a guess is replaced freely.
export function needsConfirm(puzzle) {
  return !puzzle.url_is_guess;
}

export function pickerView(res) {
  if (res?.error === "bad_url") return { mode: "notice", text: "This page can't be linked to a puzzle." };
  if (!res?.hunt) return { mode: "choose_hunt", candidates: res?.candidates ?? [] };
  return { mode: "list", hunt: res.hunt, candidates: res.candidates ?? [], puzzles: res.puzzles ?? [] };
}

// Should an open link request be dropped when *activatedTabId* becomes active in this window?
export function dropRequestOnActivate(req, activatedTabId) {
  return !!req && req.tabId !== activatedTabId;
}

const trim = (u) => String(u ?? "").replace(/\/+$/, "");
// Replace a hand-set url only after a confirmation, unless it already equals the new one.
export function needsConfirmFor(puzzle, newUrl) {
  return needsConfirm(puzzle) && trim(puzzle.url) !== trim(newUrl);
}

// A dashboard without the page-match route answers 404 with no "not_found" body.
export function pickerLoadNotice(res, huntUid) {
  if (!huntUid && res?.status === 405) return "This dashboard doesn't support linking pages yet.";
  if (!huntUid && res?.status === 404 && res.error !== "not_found") return "This dashboard doesn't support linking pages yet.";
  return null;
}

// What the panel offers under the head for the current snapshot.
export function pageOffers(snap) {
  const src = snap?.pageMatch?.source;
  return {
    notThis: (src === "exact" || src === "key" || src === "override") && !!snap?.puzzle,
    whichPuzzle: !!snap?.pageMatch?.offerPicker,
  };
}

// "Not this puzzle?" / "Which puzzle is this page?" open the picker as a granted correction.
export function correctionRequest(snap, windowId) {
  const pm = snap?.pageMatch;
  if (!pm) return null;
  return {
    kind: "correct", tabId: snap.tabId, windowId, url: pm.url, title: pm.title,
    linkUrl: null, hintUid: pm.huntUid, granted: true, matched: pm.matched,
  };
}

// "Show its chat here" needs the site's grant; "Make this its page" is always available. A right-clicked
// link only links: an override would land on the tab's own page (req.url), not on the link.
// On an exactly-matched page an override would do nothing (the stored link wins), so only linking remains,
// unless the link is several hunts' and only the window's current hunt picked one (`narrowed`): an override
// stands there (resolvePage), so it is offered as on an ambiguous page.
export function pickerActions(req) {
  const exact = req?.matched?.kind === "exact" && req.matched.narrowed !== true;
  return req?.granted && !req.linkUrl && !exact ? ["show_here", "make_page"] : ["make_page"];
}

// The top "General (hunt chat)" row is a per-page override like "Show its chat here", so it follows the
// same rules, and needs a hunt to point at.
export function showGeneralRow(req, huntUid) {
  return !!huntUid && pickerActions(req).includes("show_here");
}

// Every correction on a granted site is worth logging: the panel's "Not this puzzle?", a press the key
// match could not answer, and a press on a key-matched page where the solver chose another puzzle.
export function shouldLogFeedback(req, chosenPuzzleId) {
  if (!req?.granted) return false;
  if (req.kind === "correct" || ["none", "ambiguous"].includes(req.matched?.kind)) return true;
  return ["puzzle", "group"].includes(req.matched?.kind) && chosenPuzzleId !== req.matched.puzzle_id;
}

const withoutNarrowed = ({ narrowed: _narrowed, ...rest }) => rest;

export function feedbackBody({ req, huntUid, puzzleId, action }) {
  return {
    page_url: req.linkUrl ?? req.url,
    title: req.linkUrl ? "" : (req.title ?? ""), // a link press's title is the source page's, not the link's
    hunt_uid: huntUid ?? null,
    matched: req.matched ? withoutNarrowed(req.matched) : null, // the server's payload is unchanged
    chosen_puzzle_id: puzzleId,
    action,
  };
}

// The other puzzles in the list whose stored link, guessed or hand-set, is exactly this address as the
// key table matches it (normalisePageUrl, as the server checks): linking here too would leave the page
// matching several puzzles.
export function linkHolders(puzzles, chosen, url) {
  const page = normalisePageUrl(url);
  if (!page) return [];
  return (puzzles ?? []).filter((p) => p.id !== chosen.id && normalisePageUrl(p.url) === page);
}

// The puzzles in the list whose stored link is exactly this address. Such a page shows that puzzle
// whatever else is chosen (the stored link wins), so when the link is wrong the way out is to remove it.
export function pageHolders(puzzles, url) {
  const page = normalisePageUrl(url);
  if (!page) return [];
  return (puzzles ?? []).filter((p) => normalisePageUrl(p.url) === page);
}

// "Remove its link": the request, the confirm, and what to say afterwards. The server checks the link
// is still the one listed (`expected_url`), and leaves the puzzle with no link.
export function unlinkBody(p) {
  return { unlink: true, expected_url: p.url ?? "" };
}

export function unlinkConfirm(p) {
  return { text: `Remove this page as ${p.name}'s link? ${p.name} will have no link until one is set.`, button: "Remove link" };
}

export function unlinkNotice(res) {
  if (res?.status === 409 && res.error === "url_changed") return "That puzzle's link changed since the list loaded. Nothing was removed.";
  if (res?.error) return `Could not remove the link (${res.error})`;
  if (res?.sheet_updated === false) return "Link removed. The puzzle's sheet still shows the old link.";
  return "Link removed";
}

const names = (list) => (list.length < 2 ? list[0] : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`);

// The one confirm before "Make this its page", or null to link straight away. A move (the address is
// other puzzles' link) also says when the chosen puzzle's own hand-set link goes, in the same row.
export function linkConfirm(chosen, puzzles, url) {
  const from = linkHolders(puzzles, chosen, url);
  const replaces = needsConfirmFor(chosen, url);
  if (from.length) {
    const who = names(from.map((p) => p.name));
    const head = from.length === 1 ? `This address is ${who}'s link.` : `This address is the link of ${who}.`;
    const cleared = from.length === 1 ? `${who}'s link will be cleared` : "Their links will be cleared";
    const also = replaces ? `, and ${chosen.name}'s link to ${chosen.url} will be replaced` : "";
    return {
      text: `${head} Move it to ${chosen.name}? ${cleared}${also}.`,
      button: "Move",
      move: { clearPuzzleIds: from.map((p) => p.id) },
    };
  }
  if (replaces) return { text: `Puzzle ${chosen.name} already links to ${chosen.url}. Replace it?`, button: "Replace", move: null };
  return null;
}

// The server refused a move because the other puzzle's link is no longer this address.
export function moveConflictNotice(res) {
  if (res?.status === 409 && res.error === "move_changed") {
    return "The other puzzle's link changed since the list loaded. Nothing was changed — choose again.";
  }
  return null;
}
