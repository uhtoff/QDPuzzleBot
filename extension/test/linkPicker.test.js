import { describe, expect, it } from "vitest";
import { groupBadge, pickerRows, linkPath, linkBody, linkedMessage, sharedPageNotice, dropRequestOnActivate, pickerMatchFields, needsConfirmFor, filterPuzzles, needsConfirm, pageMatchRequest, huntLabel, linkConflict, pickerView, pickerLoadNotice, pageOffers, correctionRequest, pickerActions, showGeneralRow, shouldLogFeedback, feedbackBody, linkResultNotice, linkHolders, linkConfirm, moveConflictNotice, pageHolders, unlinkBody, unlinkConfirm, unlinkNotice } from "../src/lib/linkPicker.js";

describe("pageMatchRequest", () => {
  it("pathEncodesAndOmitsEmpty", () => {
    const r = pageMatchRequest({ url: "https://x.org/a?b=1&c=2", title: "A & B", huntUid: "", hintUid: null });
    expect(r).toEqual({ path: "/api/page-match", body: { url: "https://x.org/a?b=1&c=2", title: "A & B" } });
    expect(pageMatchRequest({ url: "https://x.org", title: "", huntUid: "h1", hintUid: "h2" })).toEqual({
      path: "/api/page-match",
      body: { url: "https://x.org", hunt_uid: "h1", hint_uid: "h2" },
    });
    expect(Object.keys(pageMatchRequest({ url: "https://x.org" }).body)).toEqual(["url"]);
  });
});

describe("huntLabel", () => {
  it("appendsTeamOnlyWhenPresent", () => {
    expect(huntLabel({ name: "Hunt", team: "Alpha" })).toBe("Hunt \u2014 Alpha");
    expect(huntLabel({ name: "Hunt", team: null })).toBe("Hunt");
    expect(huntLabel({ name: "Hunt", team: "" })).toBe("Hunt");
  });
  it("gives the team alone when it already starts with the hunt's name", () => {
    expect(huntLabel({ name: "Puzzle Boat 13", team: "Puzzle Boat 13 - Queen's Dreadnoughts" })).toBe("Puzzle Boat 13 - Queen's Dreadnoughts");
    expect(huntLabel({ name: "puzzle boat 13", team: "Puzzle Boat 13" })).toBe("Puzzle Boat 13");
    // Another word that only begins the same way is not the hunt's name.
    expect(huntLabel({ name: "Hunt", team: "Hunters" })).toBe("Hunt \u2014 Hunters");
  });
});

describe("linkConflict", () => {
  it("onlyForUrlChanged409", () => {
    expect(linkConflict({ status: 409, error: "url_changed", current_url: "https://x/" })).toEqual({ currentUrl: "https://x/" });
    expect(linkConflict({ status: 409, error: "other", current_url: "https://x/" })).toBeNull();
    expect(linkConflict({ status: 404, error: "url_changed" })).toBeNull();
    expect(linkConflict(null)).toBeNull();
  });
});

describe("filterPuzzles", () => {
  it("filterAccentInsensitiveKeepsOrder", () => {
    const ps = [{ name: "Zebra Café" }, { name: "Other" }, { name: "cafe au lait" }];
    expect(filterPuzzles(ps, "CAFÉ").map((p) => p.name)).toEqual(["Zebra Café", "cafe au lait"]);
    expect(filterPuzzles(ps, "  ")).toEqual(ps);
  });
});

describe("needsConfirm", () => {
  it("confirmOnlyForHandSet", () => {
    expect(needsConfirm({ url_is_guess: false })).toBe(true);
    expect(needsConfirm({ url_is_guess: true })).toBe(false);
  });
});

describe("pickerView", () => {
  it("badUrlShowsNotice", () => {
    expect(pickerView({ error: "bad_url" }).mode).toBe("notice");
  });
  it("nullHuntChoosesHunt", () => {
    const v = pickerView({ hunt: null, candidates: [{ uid: "a", name: "A" }], puzzles: [] });
    expect(v).toEqual({ mode: "choose_hunt", candidates: [{ uid: "a", name: "A" }] });
  });
  it("listWhenHunt", () => {
    const v = pickerView({ hunt: { uid: "a", name: "A" }, candidates: [], puzzles: [{ id: 1 }] });
    expect(v.mode).toBe("list");
    expect(v.rows).toMatchObject([{ id: 1 }]);
  });
});

describe("request lifetime and confirm skip", () => {
  it("drops only for another tab", () => {
    expect(dropRequestOnActivate({ tabId: 1 }, 2)).toBe(true);
    expect(dropRequestOnActivate({ tabId: 1 }, 1)).toBe(false);
    expect(dropRequestOnActivate(null, 1)).toBe(false);
  });
  it("skips confirm for same url ignoring trailing slash", () => {
    expect(needsConfirmFor({ url_is_guess: false, url: "https://x.org/a/" }, "https://x.org/a")).toBe(false);
    expect(needsConfirmFor({ url_is_guess: false, url: "https://x.org/a" }, "https://x.org/b")).toBe(true);
    expect(needsConfirmFor({ url_is_guess: true, url: "https://x.org/a" }, "https://x.org/b")).toBe(false);
  });
});

describe("pickerLoadNotice", () => {
  it("noRouteIsUnsupported", () => {
    expect(pickerLoadNotice({ error: "404", status: 404 }, null)).toBe("This dashboard doesn't support linking pages yet.");
  });
  it("postRouteMissingIs405", () => {
    expect(pickerLoadNotice({ error: "405", status: 405 }, null)).toBe("This dashboard doesn't support linking pages yet.");
  });
  it("explicitHuntNotFoundKeepsOldPath", () => {
    expect(pickerLoadNotice({ error: "404", status: 404 }, "h1")).toBeNull();
    expect(pickerLoadNotice({ error: "not_found", status: 404 }, null)).toBeNull();
  });
  it("otherErrorsAreNotThis", () => {
    expect(pickerLoadNotice({ error: "500", status: 500 }, null)).toBeNull();
    expect(pickerLoadNotice({ hunt: null }, null)).toBeNull();
  });
});

const pm = (o = {}) => ({ source: "key", url: "https://x.org/a", title: "A", huntUid: "h1", matched: { kind: "puzzle" }, offerPicker: false, ...o });

describe("pageOffers", () => {
  it("offers 'not this puzzle' for key/override with a puzzle only", () => {
    expect(pageOffers({ puzzle: { id: 1 }, pageMatch: pm() })).toEqual({ notThis: true, whichPuzzle: false });
    expect(pageOffers({ puzzle: { id: 1 }, pageMatch: pm({ source: "override" }) }).notThis).toBe(true);
    expect(pageOffers({ puzzle: { id: 1 }, pageMatch: pm({ source: "remembered" }) }).notThis).toBe(false);
    expect(pageOffers({ puzzle: null, pageMatch: pm() }).notThis).toBe(false);
    expect(pageOffers({ puzzle: { id: 1 }, pageMatch: null })).toEqual({ notThis: false, whichPuzzle: false });
    expect(pageOffers(null)).toEqual({ notThis: false, whichPuzzle: false });
  });
  it("offers 'not this puzzle' on an exact stored-link match too", () => {
    expect(pageOffers({ puzzle: { id: 1 }, pageMatch: pm({ source: "exact" }) }).notThis).toBe(true);
  });
  it("offers 'which puzzle' from offerPicker", () => {
    expect(pageOffers({ puzzle: null, pageMatch: pm({ source: "none", offerPicker: true }) }).whichPuzzle).toBe(true);
  });
});

describe("correctionRequest", () => {
  it("copies the page match into a granted correct request", () => {
    const m = { kind: "puzzle", id: 3 };
    expect(correctionRequest({ tabId: 7, pageMatch: pm({ matched: m }) }, 2)).toEqual({
      kind: "correct", tabId: 7, windowId: 2, url: "https://x.org/a", title: "A",
      linkUrl: null, hintUid: "h1", granted: true, matched: m,
    });
  });
  it("is null without a pageMatch", () => {
    expect(correctionRequest({ tabId: 7, pageMatch: null }, 2)).toBeNull();
    expect(correctionRequest(null, 2)).toBeNull();
  });
});

describe("pickerActions", () => {
  it("offers both actions only when granted", () => {
    expect(pickerActions({ granted: true })).toEqual(["show_here", "make_page"]);
    expect(pickerActions({ granted: false })).toEqual(["make_page"]);
    expect(pickerActions({})).toEqual(["make_page"]);
    expect(pickerActions(null)).toEqual(["make_page"]);
  });
  it("a right-clicked link only offers Make this its page, even on a granted site", () => {
    // "Show its chat here" would override the tab's own page (req.url), not the link.
    expect(pickerActions({ granted: true, url: "https://h.ex/index", linkUrl: "https://h.ex/p1" })).toEqual(["make_page"]);
    expect(pickerActions({ granted: true, url: "https://h.ex/p1", linkUrl: null })).toEqual(["show_here", "make_page"]);
  });
});

describe("exact match and general row", () => {
  it("on an exact-matched page only Make this its page remains", () => {
    expect(pickerActions({ granted: true, matched: { kind: "exact" } })).toEqual(["make_page"]);
    expect(pickerActions({ granted: true, matched: { kind: "puzzle" } })).toEqual(["show_here", "make_page"]);
  });
  it("the general row needs a grant, a hunt, no link press and no exact match", () => {
    expect(showGeneralRow({ granted: true }, "h1")).toBe(true);
    expect(showGeneralRow({ granted: true }, "")).toBe(false);
    expect(showGeneralRow({ granted: true }, null)).toBe(false);
    expect(showGeneralRow({ granted: false }, "h1")).toBe(false);
    expect(showGeneralRow({ granted: true, linkUrl: "https://h.ex/p1" }, "h1")).toBe(false);
    expect(showGeneralRow({ granted: true, matched: { kind: "exact" } }, "h1")).toBe(false);
    expect(showGeneralRow(null, "h1")).toBe(false);
  });
});

describe("shouldLogFeedback", () => {
  it("logs corrections and granted unmatched presses only", () => {
    expect(shouldLogFeedback({ granted: true, kind: "correct", matched: { kind: "puzzle" } })).toBe(true);
    expect(shouldLogFeedback({ granted: true, kind: "picker", matched: { kind: "none" } })).toBe(true);
    expect(shouldLogFeedback({ granted: true, kind: "picker", matched: { kind: "ambiguous" } })).toBe(true);
    expect(shouldLogFeedback({ granted: true, kind: "picker", matched: { kind: "puzzle" } })).toBe(false);
    expect(shouldLogFeedback({ granted: false, kind: "correct", matched: { kind: "none" } })).toBe(false);
    expect(shouldLogFeedback(null)).toBe(false);
  });
  it("logs a granted press on a key-matched page only when a different puzzle is chosen", () => {
    const press = { granted: true, kind: "picker", matched: { kind: "puzzle", puzzle_id: 1, key: "rmplv" } };
    expect(shouldLogFeedback(press, 1)).toBe(false);
    expect(shouldLogFeedback(press, 2)).toBe(true);
    const group = { granted: true, kind: "picker", matched: { kind: "group", puzzle_id: 3, group_id: 10, key: "younglink" } };
    expect(shouldLogFeedback(group, 3)).toBe(false);
    expect(shouldLogFeedback(group, 1)).toBe(true);
    expect(shouldLogFeedback({ ...press, granted: false }, 2)).toBe(false);
  });
});

describe("feedbackBody", () => {
  it("prefers linkUrl, with no title (the press's title is the source page's, not the link's)", () => {
    const m = { kind: "none" };
    expect(feedbackBody({ req: { url: "https://x.org/a", linkUrl: "https://x.org/b", title: "T", matched: m }, huntUid: "h1", puzzleId: 5, action: "make_page" })).toEqual({
      page_url: "https://x.org/b", title: "", hunt_uid: "h1", matched: m, chosen_puzzle_id: 5, action: "make_page",
    });
  });
  it("without a linkUrl logs the page's own url and title, and fills missing values", () => {
    const m = { kind: "none" };
    expect(feedbackBody({ req: { url: "https://x.org/a", linkUrl: null, title: "T", matched: m }, huntUid: "h1", puzzleId: 5, action: "make_page" })).toEqual({
      page_url: "https://x.org/a", title: "T", hunt_uid: "h1", matched: m, chosen_puzzle_id: 5, action: "make_page",
    });
    expect(feedbackBody({ req: { url: "https://x.org/a" }, puzzleId: 5, action: "show_here" })).toEqual({
      page_url: "https://x.org/a", title: "", hunt_uid: null, matched: null, chosen_puzzle_id: 5, action: "show_here",
    });
  });
});

describe("pickerMatchFields", () => {
  it("a link press sends the link's address and no title (the title is the source page's)", () => {
    expect(pickerMatchFields({ url: "https://src.test/p", title: "Source", linkUrl: "https://dst.test/q" })).toEqual({ url: "https://dst.test/q", title: "" });
  });
  it("a page press sends the page's address and title", () => {
    expect(pickerMatchFields({ url: "https://src.test/p", title: "Source" })).toEqual({ url: "https://src.test/p", title: "Source" });
  });
});

describe("linkResultNotice (the link route saved the link but not the sheet cell)", () => {
  const NOTICE = "Linked. The puzzle's sheet still shows the old link — choose it again to update the sheet.";

  it("tells the solver when the sheet cell write failed", () => {
    expect(linkResultNotice({ ok: true, sheet_updated: false })).toBe(NOTICE);
  });

  it("says nothing when the sheet was updated, or an older server does not say", () => {
    expect(linkResultNotice({ ok: true, sheet_updated: true })).toBeNull();
    expect(linkResultNotice({ ok: true })).toBeNull();
  });

  it("leaves error responses to the existing error handling", () => {
    expect(linkResultNotice({ error: "url_changed", status: 409, sheet_updated: false })).toBeNull();
    expect(linkResultNotice({ error: "network", sheet_updated: false })).toBeNull();
    expect(linkResultNotice({ authRequired: true, sheet_updated: false })).toBeNull();
    expect(linkResultNotice(null)).toBeNull();
  });
});

describe("linkHolders", () => {
  const page = "https://x.org/puzzles/tide";
  const chosen = { id: 1, name: "Two Face", url: "", url_is_guess: true };
  const other = { id: 2, name: "Flight Risk", url: page, url_is_guess: false };
  const third = { id: 3, name: "Sea Shanty", url: "https://x.org/puzzles/shanty", url_is_guess: false };

  it("findsEveryOtherPuzzleHoldingThisAddress", () => {
    const fourth = { id: 4, name: "Kite", url: page + "/", url_is_guess: false };
    expect(linkHolders([third, other, chosen, fourth], chosen, page)).toEqual([other, fourth]);
  });
  it("matchesLikeTheKeyTableSlashAndFragmentButNotQuery", () => {
    expect(linkHolders([{ ...other, url: page + "/" }], chosen, page + "#frag").map((p) => p.id)).toEqual([2]);
    expect(linkHolders([{ ...other, url: page + "?part=2" }], chosen, page + "?part=1")).toEqual([]);
  });
  it("aGuessedLinkCountsToo", () => {
    expect(linkHolders([{ ...other, url_is_guess: true }], chosen, page).map((p) => p.id)).toEqual([2]);
  });
  it("neverTheChosenPuzzleItself", () => {
    expect(linkHolders([{ ...chosen, url: page }], { ...chosen, url: page }, page)).toEqual([]);
  });
  it("noneWhenNobodyHoldsItOrTheAddressIsBlank", () => {
    expect(linkHolders([third, chosen], chosen, page)).toEqual([]);
    expect(linkHolders([{ ...other, url: "" }], chosen, "")).toEqual([]);
    expect(linkHolders(undefined, chosen, page)).toEqual([]);
  });
});

describe("linkConfirm", () => {
  const page = "https://x.org/puzzles/tide";
  const other = { id: 2, name: "Flight Risk", url: page, url_is_guess: false };

  it("noConfirmForAFreeLink", () => {
    expect(linkConfirm({ id: 1, name: "Two Face", url: "", url_is_guess: true }, [other], "https://x.org/puzzles/face")).toBeNull();
  });
  it("replaceOnlyKeepsTheExistingWording", () => {
    const p = { id: 1, name: "Two Face", url: "https://x.org/old", url_is_guess: false };
    expect(linkConfirm(p, [p], page)).toEqual({
      text: "Puzzle Two Face already links to https://x.org/old. Replace it?",
      button: "Replace",
      move: null,
    });
  });
  it("moveWarnsAndNamesBothPuzzles", () => {
    const p = { id: 1, name: "Two Face", url: "https://x.org/guess", url_is_guess: true };
    expect(linkConfirm(p, [p, other], page)).toEqual({
      text: "This address is Flight Risk's link. Move it to Two Face? Flight Risk's link will be cleared.",
      button: "Move",
      move: { clearIds: [2] },
    });
  });
  it("moveOntoAHandSetLinkSaysBothInOneConfirm", () => {
    const p = { id: 1, name: "Two Face", url: "https://x.org/old", url_is_guess: false };
    expect(linkConfirm(p, [p, other], page)).toEqual({
      text: "This address is Flight Risk's link. Move it to Two Face? Flight Risk's link will be cleared, and Two Face's link to https://x.org/old will be replaced.",
      button: "Move",
      move: { clearIds: [2] },
    });
  });
  it("moveWhenTheChosenAlreadyHoldsItToo", () => {
    const p = { id: 1, name: "Two Face", url: page, url_is_guess: false };
    expect(linkConfirm(p, [p, other], page)).toEqual({
      text: "This address is Flight Risk's link. Move it to Two Face? Flight Risk's link will be cleared.",
      button: "Move",
      move: { clearIds: [2] },
    });
  });
});

describe("linkConfirmSeveral", () => {
  it("namesEveryHolderAndClearsThemAll", () => {
    const page = "https://x.org/puzzles/tide";
    const p = { id: 1, name: "Two Face", url: "", url_is_guess: true };
    const hold = (id, name) => ({ id, name, url: page, url_is_guess: false });
    expect(linkConfirm(p, [p, hold(2, "Flight Risk"), hold(3, "Kite"), hold(4, "Sea")], page)).toEqual({
      text: "This address is the link of Flight Risk, Kite and Sea. Move it to Two Face? Their links will be cleared.",
      button: "Move",
      move: { clearIds: [2, 3, 4] },
    });
  });
});

describe("moveConflictNotice", () => {
  it("onlyTheMoveRefusal", () => {
    expect(moveConflictNotice({ status: 409, error: "move_changed", current_url: "x" })).toBe(
      "The other puzzle's link changed since the list loaded. Nothing was changed \u2014 choose again.",
    );
    expect(moveConflictNotice({ status: 409, error: "url_changed" })).toBeNull();
    expect(moveConflictNotice({ ok: true })).toBeNull();
  });
});

// An exact link several hunts hold, made single only by the tab's hunt preference (`narrowed`): an
// override works there, so the picker offers it, as on an ambiguous page.
describe("a narrowed exact match (round 3 review)", () => {
  const req = (matched) => ({ granted: true, matched });
  it("offers Show its chat here and General like an ambiguous page", () => {
    expect(pickerActions(req({ kind: "exact", puzzle_id: 12, narrowed: true }))).toEqual(["show_here", "make_page"]);
    expect(showGeneralRow(req({ kind: "exact", puzzle_id: 12, narrowed: true }), "h1")).toBe(true);
    expect(pickerActions(req({ kind: "exact", puzzle_id: 12 }))).toEqual(["make_page"]);
    expect(showGeneralRow(req({ kind: "exact", puzzle_id: 12 }), "h1")).toBe(false);
  });
  it("the page-feedback payload does not carry `narrowed`", () => {
    const body = feedbackBody({ req: { url: "https://x.example/p", title: "t", matched: { kind: "exact", puzzle_id: 12, narrowed: true } }, huntUid: "h1", puzzleId: 12, action: "show_here" });
    expect(body.matched).toEqual({ kind: "exact", puzzle_id: 12 });
  });
});

// "Remove its link": the way out when a page is a puzzle's stored link by mistake.
describe("removing a puzzle's link from the picker", () => {
  const page = "https://pm.ex/island10/index.php?f=showPuzzle&id=DUYOQ";
  const puzzles = [
    { id: 1, name: "Puzzles", url: page },
    { id: 2, name: "Rules Lawyering", url: "https://pm.ex/island10/puzzles/pba_rules_lawyering_duyoq.pdf" },
    { id: 3, name: "Also", url: page + "#top" }, // the same page, as the extension compares links
    { id: 4, name: "Blank", url: "" },
    { id: 5, name: "Other query", url: page.replace("DUYOQ", "RMPLV") },
  ];
  it("lists exactly the puzzles whose stored link is this page", () => {
    expect(pageHolders(puzzles, page).map((p) => p.id)).toEqual([1, 3]);
    expect(pageHolders(puzzles, page + "/").map((p) => p.id)).toEqual([]); // "?..." then "/" is another query
    expect(pageHolders(puzzles, puzzles[1].url).map((p) => p.id)).toEqual([2]);
    expect(pageHolders(puzzles, "")).toEqual([]);
    expect(pageHolders(null, page)).toEqual([]);
  });
  it("asks the server to remove the link it listed", () => {
    expect(unlinkBody(puzzles[0])).toEqual({ unlink: true, expected_url: page });
    expect(unlinkBody(puzzles[1])).toEqual({ unlink: true, expected_url: puzzles[1].url });
  });
  it("names the puzzle in the confirm", () => {
    expect(unlinkConfirm(puzzles[0]).text).toContain("Puzzles's link");
    expect(unlinkConfirm(puzzles[1]).text).toContain("Rules Lawyering's link");
    expect(unlinkConfirm(puzzles[0]).button).toBe("Remove link");
  });
  it("says what happened", () => {
    expect(unlinkNotice({ ok: true })).toBe("Link removed");
    expect(unlinkNotice({ ok: true, sheet_updated: false })).toBe("Link removed. The puzzle's sheet still shows the old link.");
    expect(unlinkNotice({ status: 409, error: "url_changed" })).toBe("That puzzle's link changed since the list loaded. Nothing was removed.");
    expect(unlinkNotice({ status: 500, error: "500" })).toBe("Could not remove the link (500)");
  });
});

describe("groups in the list (1.9)", () => {
  const page = "https://x.org/rounds/garden";
  const puzzle = (id, name, more = {}) => ({ id, name, url: "", url_is_guess: true, solved: false, sheet_url: null, score: 0, ...more });
  const group = (id, name, more = {}) => ({ id, name, url: "", solved: false, score: 0, ...more });

  it("mixes puzzles and groups: not set before set, then title match, unsolved, name", () => {
    const rows = pickerRows(
      [puzzle(1, "Match set", { url: page, url_is_guess: false, score: 9 }), puzzle(2, "zebra"), puzzle(3, "Apple", { solved: true }), puzzle(4, "Guess", { url: "https://x.org/guess", score: 2 })],
      [group(1, "Éclair"), group(2, "Plum", { score: 5 }), group(3, "Olive", { url: "https://x.org/o" })],
    );
    expect(rows.map((r) => [r.name, r.group === true, r.set])).toEqual([
      ["Plum", true, false], ["Guess", false, false], ["Éclair", true, false], ["zebra", false, false], ["Apple", false, false],
      ["Match set", false, true], ["Olive", true, true],
    ]);
  });
  it("keeps an older dashboard's order, which has no scores and no groups", () => {
    const old = [{ id: 1, name: "Zed", url_is_guess: true }, { id: 2, name: "Ant", url_is_guess: true }];
    expect(pickerRows(old, undefined).map((r) => r.name)).toEqual(["Zed", "Ant"]);
    expect(pickerView({ hunt: { uid: "a" }, puzzles: old }).rows).toHaveLength(2);
  });
  it("writes to the row's own route, and clears only its own kind", () => {
    const [p, g] = pickerRows([puzzle(7, "A")], [group(7, "B")]);
    expect([linkPath(p), linkPath(g)]).toEqual(["/api/puzzles/7/link", "/api/groups/7/link"]);
    expect(linkBody(g, page, "https://x.org/was/", null)).toEqual({ url: page, expected_url: "https://x.org/was/" });
    expect(linkBody(g, page, "", { clearIds: [3] })).toEqual({ url: page, expected_url: "", clear_group_ids: [3], confirm_move: true });
    expect(linkBody(p, page, "", { clearIds: [3] })).toEqual({ url: page, expected_url: "", clear_puzzle_ids: [3], confirm_move: true });
  });
  it("a puzzle and a group may share a page: neither is asked to give it up to the other", () => {
    const rows = pickerRows([puzzle(1, "Meta", { url: page, url_is_guess: false }), puzzle(2, "Two")], [group(1, "Garden", { url: page }), group(2, "Other")]);
    const row = (name) => rows.find((r) => r.name === name);
    expect(linkHolders(rows, row("Two"), page).map((r) => r.name)).toEqual(["Meta"]);
    expect(linkHolders(rows, row("Other"), page).map((r) => r.name)).toEqual(["Garden"]);
    expect(linkHolders(rows, row("Meta"), page)).toEqual([]);
    expect(linkHolders(rows, row("Garden"), page)).toEqual([]);
    expect(linkConfirm(row("Other"), rows, page)).toEqual({
      text: "This address is group Garden's link. Move it to group Other? Group Garden's link will be cleared.", button: "Move", move: { clearIds: [1] },
    });
    expect(pageHolders(rows, page).map((r) => r.name).sort()).toEqual(["Garden", "Meta"]);
  });
  it("confirms before replacing a group's link, and says group", () => {
    const [g] = pickerRows([], [group(5, "Garden", { url: "https://x.org/old" })]);
    expect(linkConfirm(g, [g], page)).toEqual({ text: "Group Garden already links to https://x.org/old. Replace it?", button: "Replace", move: null });
    expect(linkConfirm(g, [g], "https://x.org/old/")).toBeNull();
    expect(moveConflictNotice({ status: 409, error: "move_changed" }, g)).toBe("The other group's link changed since the list loaded. Nothing was changed \u2014 choose again.");
    expect(moveConflictNotice({ status: 409, error: "page_taken", group_ids: [3] }, g)).toBe("Another group has this page now. Nothing was changed \u2014 choose again.");
    expect(unlinkConfirm(g)).toEqual({ text: "Remove this page as group Garden's link? The group will have no link until one is set.", button: "Remove link" });
    expect(unlinkNotice({ status: 409, error: "url_changed" }, g)).toBe("That group's link changed since the list loaded. Nothing was removed.");
  });
  it("says when a puzzle's page still opens on a group's chat", () => {
    const rows = pickerRows([puzzle(1, "Meta")], [group(1, "Garden", { url: page + "/" })]);
    const row = (name) => rows.find((r) => r.name === name);
    expect(sharedPageNotice(row("Meta"), rows, page)).toBe("Linked. This page is also group Garden's, so it still opens on the group's chat.");
    expect(sharedPageNotice(row("Garden"), rows, page)).toBeNull();
    expect(sharedPageNotice(row("Meta"), rows, "https://x.org/p/meta")).toBeNull();
  });
  it("a group's page offers both actions, like a page nobody has", () => {
    expect(pickerActions({ granted: true, matched: { kind: "group_page", group_id: 1 } })).toEqual(["show_here", "make_page"]);
  });
  it("tells the background which one was linked, and what a move cleared", () => {
    const [p, g] = pickerRows([puzzle(7, "A", { sheet_url: "s" })], [group(8, "B")]);
    expect(linkedMessage(p, { clearIds: [3] })).toEqual({ puzzleId: 7, name: "A", sheetUrl: "s", clearPuzzleIds: [3] });
    expect(linkedMessage(g, { clearIds: [3] })).toEqual({ groupId: 8, name: "B", sheetUrl: null, clearGroupIds: [3] });
    expect(linkedMessage(g, null)).toEqual({ groupId: 8, name: "B", sheetUrl: null });
  });
});

describe("groupBadge", () => {
  it("colours a group by its target's type", () => {
    expect(["meta", "metameta", "capstone", "runaround"].map((kind) => groupBadge({ group: true, kind }))).toEqual(["meta", "metameta", "capstone", "runaround"]);
  });
  it("is plain for a group with no target, one the dashboard does not describe, and a type it does not know", () => {
    expect([{ kind: null }, {}, { kind: "toString" }, { kind: "x y" }].map((g) => groupBadge({ group: true, ...g }))).toEqual(["plain", "plain", "plain", "plain"]);
  });
  it("gives a puzzle none, a meta included", () => {
    expect([{ kind: "meta" }, { kind: null }, {}].map(groupBadge)).toEqual([null, null, null]);
  });
});
