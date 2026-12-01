// Pure helpers for the "This is the page for…" picker.

export function pageMatchPath({ url, title, huntUid, hintUid }) {
  const q = new URLSearchParams();
  q.set("url", url ?? "");
  if (title) q.set("title", title);
  if (huntUid) q.set("hunt_uid", huntUid);
  if (hintUid) q.set("hint_uid", hintUid);
  return "/api/page-match?" + q.toString();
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
  if (!huntUid && res?.status === 404 && res.error !== "not_found") return "This dashboard doesn't support linking pages yet.";
  return null;
}
