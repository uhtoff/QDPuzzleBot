import { describe, expect, it, vi, afterEach } from "vitest";
import { readFileSync } from "node:fs";
import { applyLink, groupPageOf, linkedTo, urlTokens, idTokens, lastSegment, siteOf, normalisePageUrl, siteOrigin, isSiteGranted, matchPage, matchedForLog, huntSiteRows, keyTableUpdate, createKeyRefresher, grantedHuntSite, resolvePage, grantOfferFor, pressContext, judgeTab, huntSiteListed, targetForLookup, PAGE_KEYS_PATH, PAGE_FEEDBACK_PATH, huntOfSheet, hiddenByHunt } from "../src/lib/pageKeys.js";

import { matchPage as matchPage180 } from "./fixtures/pageKeys-1.8.0.js";
import { closeVerdict, keylessTable } from "../src/lib/closeSolved.js";

const vectors = JSON.parse(readFileSync(new URL("./fixtures/url-token-vectors.json", import.meta.url), "utf8"));

const table = {
  hunts: [
    { uid: "h1", name: "Hunt One", team: "T1", sites: ["puzzleboat.com"], groups: [],
      puzzles: [{ id: 1, name: "P1", keys: ["rmplv"] }, { id: 2, name: "P2", keys: ["qwert"] }] },
    { uid: "h2", name: "Hunt Two", team: null, sites: ["oot.ex"],
      puzzles: [{ id: 3, name: "P3", keys: [] }, { id: 4, name: "P4", keys: [] }],
      groups: [{ id: 10, name: "G10", target_puzzle_id: 3, keys: ["younglink"] }, { id: 11, name: "G11", target_puzzle_id: 99, keys: ["adultlink"] }] },
  ],
};

describe("paths", () => {
  it("are pinned", () => {
    expect(PAGE_KEYS_PATH).toBe("/api/page-keys");
    expect(PAGE_FEEDBACK_PATH).toBe("/api/page-feedback");
  });
});

describe("urlTokens", () => {
  it("agrees with the server on every shared vector", () => {
    expect(vectors.length).toBeGreaterThan(0);
    for (const v of vectors) expect(urlTokens(v.url), v.url).toEqual(v.tokens);
  });
  it("returns [] for an unparseable url", () => {
    expect(urlTokens("nonsense")).toEqual([]);
  });
});

describe("siteOf", () => {
  it("strips www and lowercases https hosts only", () => {
    expect(siteOf("https://www.PuzzleBoat.com/x")).toBe("puzzleboat.com");
    expect(siteOf("http://puzzleboat.com/")).toBe("");
    expect(siteOf("nonsense")).toBe("");
  });
});

describe("normalisePageUrl", () => {
  it("drops fragment and trailing slash, keeps query", () => {
    expect(normalisePageUrl("https://h.ex/a/?q=1#f")).toBe("https://h.ex/a?q=1");
    expect(normalisePageUrl("https://h.ex/")).toBe("https://h.ex");
    expect(normalisePageUrl("nonsense")).toBe("");
    expect(normalisePageUrl("https://h.ex/a?q=1")).not.toBe(normalisePageUrl("https://h.ex/a?q=2"));
  });
});

describe("site grants", () => {
  it("siteOrigin and isSiteGranted", () => {
    expect(siteOrigin("puzzleboat.com")).toBe("https://*.puzzleboat.com/*");
    for (const o of ["https://*.puzzleboat.com/*", "https://*/*", "*://*/*", "<all_urls>"]) {
      expect(isSiteGranted("puzzleboat.com", [o])).toBe(true);
    }
    expect(isSiteGranted("puzzleboat.com", [])).toBe(false);
    expect(isSiteGranted("puzzleboat.com", ["https://*.other.ex/*"])).toBe(false);
    expect(isSiteGranted("puzzleboat.com", ["https://quarantinedecrypters.com/*"])).toBe(false);
  });
  it("a parent-domain grant covers the domain and its subdomains, not a lookalike", () => {
    const parent = ["https://*.example.org/*"];
    expect(isSiteGranted("puzzles.example.org", parent)).toBe(true);
    expect(isSiteGranted("a.b.example.org", parent)).toBe(true);
    expect(isSiteGranted("example.org", parent)).toBe(true);
    expect(isSiteGranted("badexample.org", parent)).toBe(false);
    expect(isSiteGranted("example.org.evil.ex", parent)).toBe(false);
    expect(isSiteGranted("example.org", ["https://*.puzzles.example.org/*"])).toBe(false);
    expect(isSiteGranted("puzzles.example.org", ["http://*.example.org/*"])).toBe(false);
  });
  it("an exact-host grant covers that site only", () => {
    expect(isSiteGranted("puzzles.example.org", ["https://puzzles.example.org/*"])).toBe(true);
    expect(isSiteGranted("example.org", ["https://puzzles.example.org/*"])).toBe(false);
    expect(isSiteGranted("puzzles.example.org", ["https://example.org/*"])).toBe(false);
  });
});

describe("matchPage", () => {
  it("matches a puzzle by key", () => {
    const m = matchPage(table, "https://www.puzzleboat.com/index.php?f=showPuzzle&id=RMPLV");
    expect(m).toMatchObject({ kind: "puzzle", huntUid: "h1", key: "rmplv" });
    expect(m.puzzle.id).toBe(1);
    expect(m.group).toBeNull();
  });
  it("matches a percent-encoded PDF to its puzzle", () => {
    const m = matchPage(table, "https://puzzleboat.com/files/Flight%20Risks%20(RMPLV).pdf");
    expect(m.kind).toBe("puzzle");
    expect(m.puzzle.id).toBe(1);
  });
  it("is ambiguous when two puzzles hit in one hunt", () => {
    const m = matchPage(table, "https://puzzleboat.com/rmplv/qwert");
    expect(m).toMatchObject({ kind: "ambiguous", huntUid: "h1" });
  });
  it("matches a group to its target puzzle", () => {
    const m = matchPage(table, "https://oot.ex/oot/younglink/hint.pdf");
    expect(m).toMatchObject({ kind: "group", huntUid: "h2", key: "younglink" });
    expect(m.group.id).toBe(10);
    expect(m.puzzle.id).toBe(3);
  });
  it("skips a group whose target is missing", () => {
    expect(matchPage(table, "https://oot.ex/oot/adultlink/x").kind).toBe("none");
  });
  it("a plain group, and a group's own link, change no match (1.8.0 reads the 1.9 server's table)", () => {
    const before = { hunts: [{ uid: "h", name: "H", team: null, sites: ["s.ex"],
      puzzles: [{ id: 1, name: "P1", url: "https://s.ex/p/one", keys: ["alphaone"] }, { id: 2, name: "M", url: "", keys: [] }],
      groups: [{ id: 5, name: "G", target_puzzle_id: 2, keys: ["roundword"] }] }] };
    const after = structuredClone(before);
    after.hunts[0].groups[0].url = "https://s.ex/rounds/gee";
    after.hunts[0].groups.push({ id: 6, name: "Plain", url: "https://s.ex/p/one", target_puzzle_id: null, keys: [] });
    const pages = { "https://s.ex/p/one": "exact", "https://s.ex/x/alphaone": "puzzle", "https://s.ex/roundword/hint": "group", "https://s.ex/rounds/gee": "none" };
    for (const [url, kind] of Object.entries(pages)) {
      const was = matchPage180(before, url);
      const now = matchPage180(after, url);
      expect(was.kind, url).toBe(kind);
      expect({ ...now, group: now.group?.id }, url).toEqual({ ...was, group: was.group?.id });
    }
  });
  it("a group's own link changes only what that page is", () => {
    const before = { hunts: [{ uid: "h", name: "H", sites: ["s.ex"],
      puzzles: [{ id: 1, name: "P1", url: "https://s.ex/p/one", keys: ["alphaone"] }, { id: 2, name: "M", url: "", keys: [] }],
      groups: [{ id: 5, name: "G", target_puzzle_id: 2, keys: ["roundword"] }] }] };
    const after = structuredClone(before);
    after.hunts[0].groups[0].url = "https://s.ex/rounds/gee";
    expect(matchPage(after, "https://s.ex/rounds/gee")).toMatchObject({ kind: "group_page", group: { id: 5 } });
    for (const url of ["https://s.ex/p/one", "https://s.ex/x/alphaone", "https://s.ex/p/none"]) expect(matchPage(after, url)).toEqual(matchPage(before, url));
    expect(matchPage(after, "https://s.ex/roundword/hint")).toMatchObject({ kind: "group", puzzle: { id: 2 } });
  });
  it("is none off-site or without a key", () => {
    expect(matchPage(table, "https://other.ex/rmplv").kind).toBe("none");
    expect(matchPage(table, "https://puzzleboat.com/index.php").kind).toBe("none");
    expect(matchPage(table, "nonsense").kind).toBe("none");
  });
  it("a puzzle hit beats a group hit", () => {
    const t = { hunts: [{ uid: "h", name: "H", team: null, sites: ["a.ex"],
      puzzles: [{ id: 1, keys: ["pk"] }, { id: 2, keys: [] }],
      groups: [{ id: 5, target_puzzle_id: 2, keys: ["gk"] }] }] };
    expect(matchPage(t, "https://a.ex/pk/gk")).toMatchObject({ kind: "puzzle", key: "pk" });
  });
  it("two groups hitting is ambiguous", () => {
    const t = { hunts: [{ uid: "h", name: "H", team: null, sites: ["a.ex"],
      puzzles: [{ id: 1, keys: [] }],
      groups: [{ id: 5, target_puzzle_id: 1, keys: ["g1"] }, { id: 6, target_puzzle_id: 1, keys: ["g2"] }] }] };
    expect(matchPage(t, "https://a.ex/g1/g2")).toMatchObject({ kind: "ambiguous", huntUid: "h" });
  });
  it("two hunts sharing a site with one hit each is ambiguous with no hunt", () => {
    const t = { hunts: [
      { uid: "a", name: "A", team: null, sites: ["s.ex"], puzzles: [{ id: 1, keys: ["k1"] }], groups: [] },
      { uid: "b", name: "B", team: null, sites: ["s.ex"], puzzles: [{ id: 2, keys: ["k2"] }], groups: [] },
    ] };
    expect(matchPage(t, "https://s.ex/k1/k2")).toMatchObject({ kind: "ambiguous", huntUid: null });
  });
});

describe("matchPage: last path segment (GPH /solve/<slug>)", () => {
  // Guessed links: no keys, so before this only the exact /puzzles/<slug> page matched.
  const gph = (puzzles, extra = []) => ({ hunts: [
    { uid: "g", name: "GPH", team: null, sites: ["gph.ex"], groups: [], puzzles }, ...extra] });
  const P = (id, url) => ({ id, name: `P${id}`, url, keys: [] });

  it("lastSegment decodes and lowercases the last non-empty segment", () => {
    expect(lastSegment("https://gph.ex/solve/Big%20Fish/")).toBe("big fish");
    expect(lastSegment("https://gph.ex/")).toBe("");
  });
  it("the solve page shows its puzzle, and resolves like a key match", () => {
    const t = gph([P(1, "https://gph.ex/puzzles/big-fish"), P(2, "https://gph.ex/puzzles/small-fry")]);
    const m = matchPage(t, "https://gph.ex/solve/big-fish");
    expect(m).toMatchObject({ kind: "segment", huntUid: "g", key: null });
    expect(m.puzzle.id).toBe(1);
    expect(resolvePage({ match: m })).toMatchObject({ source: "key", target: { puzzleId: 1 } });
  });
  it("the stored link itself is still an exact match", () => {
    const t = gph([P(1, "https://gph.ex/puzzles/big-fish"), P(2, "https://gph.ex/puzzles/small-fry")]);
    expect(matchPage(t, "https://gph.ex/puzzles/big-fish").kind).toBe("exact");
  });
  it("a key match beats a segment match", () => {
    const t = gph([{ ...P(1, "https://gph.ex/puzzles/big-fish"), keys: [] }, { ...P(2, "https://gph.ex/x/y"), keys: ["zebra"] }]);
    expect(matchPage(t, "https://gph.ex/zebra/big-fish")).toMatchObject({ kind: "puzzle", key: "zebra" });
  });
  it("a segment several of the hunt's links share names no puzzle", () => {
    const t = gph([P(1, "https://gph.ex/round1/cover"), P(2, "https://gph.ex/round2/cover")]);
    expect(matchPage(t, "https://gph.ex/solve/cover").kind).toBe("none");
  });
  it("a query-string page is identified by its query, not its path", () => {
    // index.php?id=… serves every puzzle: one remaining such link must not claim them all.
    const t = gph([P(2, "https://gph.ex/index.php?id=QWERT")]);
    expect(matchPage(t, "https://gph.ex/index.php?id=RMPLV").kind).toBe("none");
    expect(matchPage(gph([P(1, "https://gph.ex/puzzles/big-fish")]), "https://gph.ex/solve/big-fish?x=1").kind).toBe("none");
  });
  it("a bare number or a generic name is never a slug", () => {
    expect(matchPage(gph([P(1, "https://gph.ex/puzzles/3")]), "https://gph.ex/rounds/3").kind).toBe("none");
    expect(matchPage(gph([P(1, "https://gph.ex/a/index.html")]), "https://gph.ex/b/index.html").kind).toBe("none");
  });
  it("a stored link on another site does not count", () => {
    const t = gph([P(1, "https://docs.google.com/d/big-fish")]);
    expect(matchPage(t, "https://gph.ex/solve/big-fish").kind).toBe("none");
  });
  it("two hunts on one site follow the current hunt", () => {
    const other = { uid: "o", name: "Other", team: null, sites: ["gph.ex"], groups: [],
      puzzles: [P(9, "https://gph.ex/puzzles/big-fish")] };
    const t = gph([P(1, "https://gph.ex/puzzles/big-fish")], [other]);
    expect(matchPage(t, "https://gph.ex/solve/big-fish")).toMatchObject({ kind: "ambiguous", huntUid: null });
    expect(matchPage(t, "https://gph.ex/solve/big-fish", { hunt: "o" }).puzzle.id).toBe(9);
  });
  it("Close solved takes a segment match as its puzzle's own page", () => {
    const t = gph([P(1, "https://gph.ex/puzzles/big-fish")]);
    const judged = judgeTab({ url: "https://gph.ex/solve/big-fish" },
      { table: t, origins: ["https://*.gph.ex/*"], override: null });
    expect(judged).toEqual({ puzzleId: 1, override: false, key: null, idKey: "big-fish" });
    // A solved puzzle's tab, left on its solve page: Close solved closes it.
    const judge = (tab) => judgeTab(tab, { table: t, origins: ["https://*.gph.ex/*"], override: null });
    const stored = "https://gph.ex/puzzles/big-fish";
    const tab = { url: "https://gph.ex/solve/big-fish", status: "complete" };
    expect(closeVerdict({ kind: "keyed", puzzleId: 1, storedUrl: stored }, tab, () => false, judge).close).toBe(true);
    expect(closeVerdict({ kind: "page", puzzleId: 1, openedUrl: stored, storedUrl: stored }, tab, () => false, judge).close).toBe(true);
    // Another puzzle's solve page is not this one's.
    const t2 = gph([P(1, stored), P(2, "https://gph.ex/puzzles/small-fry")]);
    const judge2 = (x) => judgeTab(x, { table: t2, origins: ["https://*.gph.ex/*"], override: null });
    expect(closeVerdict({ kind: "keyed", puzzleId: 1, storedUrl: stored },
      { url: "https://gph.ex/solve/small-fry", status: "complete" }, () => false, judge2).close).toBe(false);
  });  it("after a failed refetch, a remembered tab closes only on its opened URL, not a stale slug", () => {
    // Review 2026-12-08: the stale table kept stored links, so a tab moved on to /solve/foo closed as
    // puzzle 1's own page although puzzle 1's link had since been corrected.
    const t = keylessTable(gph([P(1, "https://gph.ex/puzzles/foo"), P(2, "https://gph.ex/puzzles/zzz")]));
    const judge = (tab) => judgeTab(tab, { table: t, origins: ["https://*.gph.ex/*"], override: null });
    const item = { kind: "page", puzzleId: 1, openedUrl: "https://gph.ex/puzzles/bar", storedUrl: "" };
    expect(closeVerdict(item, { url: "https://gph.ex/solve/foo", status: "complete" }, () => false, judge).close).toBe(false);
    expect(closeVerdict(item, { url: "https://gph.ex/puzzles/bar", status: "complete" }, () => false, judge).close).toBe(true);
  });
  it("Close solved closes the solve page when the slug's words are also its puzzle's keys", () => {
    // Review 2026-12-08: hand-set links give "Big Fish" the key "fish", so /solve/big-fish matched by
    // key, which beat the segment match, and "fish" (a name word) was no id key: the tab stayed open.
    const stored = "https://gph.ex/puzzles/big-fish";
    const t = gph([{ id: 1, name: "Big Fish", url: stored, keys: ["fish"] },
      { id: 2, name: "Small Fry", url: "https://gph.ex/puzzles/small-fry", keys: ["small"] }]);
    const judge = (tab) => judgeTab(tab, { table: t, origins: ["https://*.gph.ex/*"], override: null });
    expect(judge({ url: "https://gph.ex/solve/big-fish" })).toEqual(
      { puzzleId: 1, override: false, key: "fish", idKey: "big-fish" });
    const tab = { url: "https://gph.ex/solve/big-fish", status: "complete" };
    expect(closeVerdict({ kind: "keyed", puzzleId: 1, storedUrl: stored }, tab, () => false, judge).close).toBe(true);
    // A key match whose page slug is not the puzzle's own gets no id key from it.
    expect(judge({ url: "https://gph.ex/solve/fish-tank" }).idKey).toBe(null);
  });
});

describe("matchPage: an exact stored link (D1) and several hunts on one site (R-C)", () => {
  const A1 = "https://s.ex/puzzles/alpha_k1.pdf";
  const B2 = "https://s.ex/puzzles/beta_k2.pdf";
  const exactTable = { hunts: [{ uid: "a", name: "A", team: null, sites: ["s.ex"], groups: [],
    puzzles: [{ id: 1, keys: ["k1", "beta"], url: A1, url_is_guess: false }, { id: 2, keys: ["k2"], url: B2, url_is_guess: false }, { id: 3, keys: [], url: "" }] }] };
  // Two hunts list the same site and the same pages (an earlier run of the hunt).
  const twoHunts = { hunts: [
    { uid: "a", name: "A", team: null, sites: ["s.ex"], groups: [], puzzles: [{ id: 1, keys: ["k1"], url: A1 }, { id: 2, keys: ["k2"], url: B2 }] },
    { uid: "b", name: "B", team: null, sites: ["s.ex"], groups: [], puzzles: [{ id: 101, keys: ["k1"], url: A1 }, { id: 102, keys: ["k2"], url: B2 }] },
  ] };
  it("a page exactly on a puzzle's stored link is that puzzle, before any key", () => {
    // B2 also holds token "beta", one of puzzle 1's keys: only the exact link decides.
    const m = matchPage(exactTable, B2);
    expect(m).toMatchObject({ kind: "exact", huntUid: "a", key: null, group: null });
    expect(m.puzzle.id).toBe(2);
  });
  it("exact means normalisePageUrl-equal: a trailing slash or #fragment still matches, another query does not", () => {
    expect(matchPage(exactTable, A1 + "#page=2").kind).toBe("exact");
    expect(matchPage(exactTable, A1 + "/").kind).toBe("exact");
    expect(matchPage(exactTable, A1 + "?v=2").kind).toBe("puzzle");
  });
  it("exact hits in two hunts follow the given hunt, else are ambiguous", () => {
    expect(matchPage(twoHunts, A1)).toMatchObject({ kind: "ambiguous", huntUid: null });
    expect(matchPage(twoHunts, A1, { hunt: "b" })).toMatchObject({ kind: "exact", huntUid: "b" });
    expect(matchPage(twoHunts, A1, { hunt: "b" }).puzzle.id).toBe(101);
    expect(matchPage(twoHunts, A1, { hunt: "a" }).puzzle.id).toBe(1);
    expect(matchPage(twoHunts, A1, { hunt: "zz" }).kind).toBe("ambiguous");
  });
  it("key hits in two hunts follow the given hunt", () => {
    const html = "https://s.ex/index.php?id=K2";
    expect(matchPage(twoHunts, html).kind).toBe("ambiguous");
    const m = matchPage(twoHunts, html, { hunt: "a" });
    expect(m).toMatchObject({ kind: "puzzle", huntUid: "a", key: "k2" });
    expect(m.puzzle.id).toBe(2);
    expect(matchPage(twoHunts, html, { hunt: "b" }).puzzle.id).toBe(102);
  });
  // 2026-12-02: was "a page only one hunt holds is that hunt's, whatever hunt is given". The user's rule:
  // working in one team's hunt, a page on that hunt's own site never shows another team's chat.
  it("a page only another hunt holds matches nothing while the given hunt lists the site", () => {
    const t = { hunts: [twoHunts.hunts[0], { ...twoHunts.hunts[1], puzzles: [{ id: 102, keys: ["k2"], url: B2 }] }] };
    expect(matchPage(t, A1, { hunt: "b" })).toMatchObject({ kind: "none", huntUid: null, puzzle: null });
    expect(matchPage(t, "https://s.ex/index.php?id=K1", { hunt: "b" }).kind).toBe("none");
    // The given hunt's own page still matches, and with no hunt the page is the holder's.
    expect(matchPage(t, B2, { hunt: "b" }).puzzle.id).toBe(102);
    expect(matchPage(t, A1).puzzle.id).toBe(1);
  });
  it("a given hunt on another site leaves the page to the hunt that holds it", () => {
    const t = { hunts: [twoHunts.hunts[0], { uid: "c", name: "C", team: null, sites: ["other.ex"], groups: [], puzzles: [{ id: 201, keys: ["zz99"], url: "https://other.ex/p/zz99" }] }] };
    expect(matchPage(t, A1, { hunt: "c" })).toMatchObject({ kind: "exact", huntUid: "a" });
    expect(matchPage(t, A1, { hunt: "c" }).puzzle.id).toBe(1);
  });
  // One team stored the puzzle's PDF, the other its HTML page: on the HTML page the given hunt's key
  // match beats the other hunt's exact link, so the chat and Close solved stay in the given hunt.
  it("the given hunt's key match beats another hunt's exact link", () => {
    const html = "https://s.ex/index.php?id=K1";
    const t = { hunts: [
      { uid: "a", name: "A", team: null, sites: ["s.ex"], groups: [], puzzles: [{ id: 1, name: "Alpha", keys: ["k1"], url: A1 }] },
      { uid: "b", name: "B", team: null, sites: ["s.ex"], groups: [], puzzles: [{ id: 101, name: "Alpha", keys: [], url: html }] },
    ] };
    expect(matchPage(t, html)).toMatchObject({ kind: "exact", huntUid: "b" });
    expect(matchPage(t, html, { hunt: "b" })).toMatchObject({ kind: "exact", huntUid: "b" });
    const m = matchPage(t, html, { hunt: "a" });
    expect(m).toMatchObject({ kind: "puzzle", huntUid: "a", key: "k1" });
    expect(m.puzzle.id).toBe(1);
    // Close solved pressed on A's board: the page is A's puzzle's, through its code.
    expect(judgeTab({ url: html }, { table: t, origins: ["https://*.s.ex/*"], override: null, hunt: "a" })).toEqual({ puzzleId: 1, override: false, key: "k1", idKey: "k1" });
    // A hunt with no hit for the page changes nothing.
    expect(matchPage(t, html, { hunt: "zz" })).toMatchObject({ kind: "exact", huntUid: "b" });
  });
  it("group hits in two hunts follow the given hunt", () => {
    const t = { hunts: [
      { uid: "a", name: "A", team: null, sites: ["s.ex"], puzzles: [{ id: 1, keys: [] }], groups: [{ id: 5, target_puzzle_id: 1, keys: ["gk"] }] },
      { uid: "b", name: "B", team: null, sites: ["s.ex"], puzzles: [{ id: 2, keys: [] }], groups: [{ id: 6, target_puzzle_id: 2, keys: ["gk"] }] },
    ] };
    expect(matchPage(t, "https://s.ex/gk").kind).toBe("ambiguous");
    expect(matchPage(t, "https://s.ex/gk", { hunt: "b" })).toMatchObject({ kind: "group", huntUid: "b" });
  });
  it("the given hunt does not settle two hits inside it", () => {
    const t = { hunts: [
      { uid: "a", name: "A", team: null, sites: ["s.ex"], groups: [], puzzles: [{ id: 1, keys: ["k1"] }, { id: 2, keys: ["k2"] }] },
      { uid: "b", name: "B", team: null, sites: ["s.ex"], groups: [], puzzles: [{ id: 3, keys: ["k1"] }] },
    ] };
    expect(matchPage(t, "https://s.ex/k1/k2", { hunt: "a" })).toMatchObject({ kind: "ambiguous", huntUid: "a" });
  });
  it("logs an exact match with its puzzle", () => {
    expect(matchedForLog(matchPage(exactTable, B2))).toEqual({ kind: "exact", puzzle_id: 2 });
  });
});

describe("huntSiteListed", () => {
  it("is true only for a site some hunt lists", () => {
    expect(huntSiteListed(table, "https://www.puzzleboat.com/x")).toBe(true);
    expect(huntSiteListed(table, "https://other.ex/x")).toBe(false);
    expect(huntSiteListed(table, "nonsense")).toBe(false);
  });
});

describe("matchedForLog", () => {
  it("includes only present ids", () => {
    expect(matchedForLog(matchPage(table, "https://puzzleboat.com/rmplv"))).toEqual({ kind: "puzzle", puzzle_id: 1, key: "rmplv" });
    expect(matchedForLog(matchPage(table, "https://oot.ex/younglink"))).toEqual({ kind: "group", puzzle_id: 3, group_id: 10, key: "younglink" });
    expect(matchedForLog(matchPage(table, "https://other.ex/x"))).toEqual({ kind: "none" });
  });
});

describe("huntSiteRows", () => {
  it("merges hunts per site, sorted, with grant state", () => {
    const t = { hunts: [
      { uid: "a", name: "A", team: "X", sites: ["puzzleboat.com", "zed.ex"] },
      { uid: "b", name: "B", team: null, sites: ["puzzleboat.com"] },
    ] };
    expect(huntSiteRows(t, ["https://*.zed.ex/*"])).toEqual([
      { site: "puzzleboat.com", hunts: ["A — X", "B"], granted: false, viaWildcard: false, allowedVia: null },
      { site: "zed.ex", hunts: ["A — X"], granted: true, viaWildcard: false, allowedVia: null },
    ]);
  });
  it("marks a site granted only through a wildcard, which a per-site Remove cannot take back", () => {
    const t = { hunts: [{ uid: "a", name: "A", team: null, sites: ["puzzleboat.com", "zed.ex"] }] };
    for (const wild of ["https://*/*", "*://*/*", "<all_urls>"]) {
      expect(huntSiteRows(t, [wild, "https://*.zed.ex/*"])).toEqual([
        { site: "puzzleboat.com", hunts: ["A"], granted: true, viaWildcard: true, allowedVia: "Allowed (all sites)" },
        { site: "zed.ex", hunts: ["A"], granted: true, viaWildcard: false, allowedVia: null },
      ]);
    }
  });
  it("shows a site covered by a parent-domain or exact-host grant like a wildcard grant, naming the grant", () => {
    const t = { hunts: [{ uid: "a", name: "A", team: null, sites: ["example.org", "puzzles.example.org", "x.ex", "badexample.org"] }] };
    expect(huntSiteRows(t, ["https://*.example.org/*", "https://x.ex/*"])).toEqual([
      { site: "badexample.org", hunts: ["A"], granted: false, viaWildcard: false, allowedVia: null },
      { site: "example.org", hunts: ["A"], granted: true, viaWildcard: false, allowedVia: null }, // its own pattern: Remove
      { site: "puzzles.example.org", hunts: ["A"], granted: true, viaWildcard: true, allowedVia: "Allowed via *.example.org" },
      { site: "x.ex", hunts: ["A"], granted: true, viaWildcard: true, allowedVia: "Allowed via https://x.ex/*" },
    ]);
  });
  it("names the broad grant first when a site is covered by both a broad and a parent-domain grant", () => {
    const t = { hunts: [{ uid: "a", name: "A", team: null, sites: ["puzzles.example.org"] }] };
    expect(huntSiteRows(t, ["https://*.example.org/*", "<all_urls>"])[0].allowedVia).toBe("Allowed (all sites)");
  });
});

describe("keyTableUpdate", () => {
  const prev = { origin: "o", hunts: [{ uid: "old" }] };
  it("takes a hunts array", () => {
    const x = { uid: "h1" };
    expect(keyTableUpdate({ hunts: [x] }, prev)).toEqual({ hunts: [x] });
  });
  it("an older dashboard (404/405) is an empty table", () => {
    expect(keyTableUpdate({ error: "not_found", status: 404 }, prev)).toEqual({ hunts: [] });
    expect(keyTableUpdate({ status: 405 }, prev)).toEqual({ hunts: [] });
  });
  it("keeps the previous table on auth, other errors and a malformed body", () => {
    expect(keyTableUpdate({ authRequired: true }, prev)).toBe(prev);
    expect(keyTableUpdate({ status: 500, error: "x" }, prev)).toBe(prev);
    expect(keyTableUpdate({}, prev)).toBe(prev);
    expect(keyTableUpdate({ hunts: "no" }, prev)).toBe(prev);
  });
});

describe("createKeyRefresher", () => {
  afterEach(() => vi.useRealTimers());
  it("collapses a burst of changes into one refresh after the last", () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    const r = createKeyRefresher({ refresh });
    r.changed("h1");
    vi.advanceTimersByTime(4000);
    r.changed("h1");
    vi.advanceTimersByTime(4000);
    expect(refresh).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1500);
    expect(refresh).toHaveBeenCalledTimes(1);
  });
  it("refetches once, after the delay, for a hunt it does not hold yet (newly created or visible)", () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    const r = createKeyRefresher({ refresh });
    r.changed("zz");
    vi.advanceTimersByTime(4900);
    expect(refresh).not.toHaveBeenCalled();
    r.changed("zz"); // a burst still collapses into one refresh after the last
    vi.advanceTimersByTime(4900);
    expect(refresh).not.toHaveBeenCalled();
    vi.advanceTimersByTime(200);
    expect(refresh).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(20000);
    expect(refresh).toHaveBeenCalledTimes(1);
  });
  it("cancel drops a pending refresh", () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    const r = createKeyRefresher({ refresh });
    r.changed("h1");
    r.cancel();
    vi.advanceTimersByTime(20000);
    expect(refresh).not.toHaveBeenCalled();
  });
});

describe("grantedHuntSite", () => {
  const url = "https://www.puzzleboat.com/index.php?f=showPuzzle&id=RMPLV";
  it("is the site when it is a hunt's and granted", () => {
    expect(grantedHuntSite(table, url, ["https://*.puzzleboat.com/*"])).toBe("puzzleboat.com");
  });
  it("is null for a granted site that is no hunt's", () => {
    expect(grantedHuntSite(table, "https://elsewhere.com/p/1", ["https://*.elsewhere.com/*"])).toBeNull();
  });
  it("is null for a hunt's site that is not granted", () => {
    expect(grantedHuntSite(table, url, ["https://*.oot.ex/*"])).toBeNull();
    expect(grantedHuntSite(table, url, undefined)).toBeNull();
  });
  it("is null for an unreadable or non-https URL, or no table", () => {
    expect(grantedHuntSite(table, "http://puzzleboat.com/x", ["https://*/*"])).toBeNull();
    expect(grantedHuntSite(table, "", ["https://*/*"])).toBeNull();
    expect(grantedHuntSite(null, url, ["https://*/*"])).toBeNull();
  });
});

describe("resolvePage", () => {
  const p1 = { id: 1, name: "P1", keys: ["rmplv"], sheet_url: "https://docs.google.com/spreadsheets/d/P1SS/edit#gid=0" };
  const p3 = { id: 3, name: "P3", keys: [] };
  const ov = { huntUid: "h9", puzzleId: 7, sheetUrl: null };
  const P = { kind: "puzzle", huntUid: "h1", puzzle: p1, group: null, key: "rmplv" };
  const G = { kind: "group", huntUid: "h1", puzzle: p3, group: { id: 10 }, key: "younglink" };
  const A = { kind: "ambiguous", huntUid: "h1", puzzle: null, group: null, key: null };
  const N = { kind: "none", huntUid: null, puzzle: null, group: null, key: null };
  const rem = { spreadsheetId: "REMSS", gid: "0" };
  const E_URL = "https://s.ex/p1";
  const E = { kind: "exact", huntUid: "h1", puzzle: p1, group: null, key: null };
  const gen = { huntUid: "h1", general: true };
  const REM_URL = "https://s.ex/remembered";
  const remAt = { ...rem, url: REM_URL };
  it.each([
    ["ov + P + rem", { override: ov, match: P, remembered: rem }, { source: "override", target: ov, offerPicker: false }],
    ["ov + A", { override: ov, match: A, remembered: null }, { source: "override", target: ov, offerPicker: false }],
    ["P + rem", { override: null, match: P, remembered: rem }, { source: "key", target: { huntUid: "h1", puzzleId: 1, sheetUrl: p1.sheet_url }, offerPicker: false }],
    ["G + rem", { override: null, match: G, remembered: rem }, { source: "key", target: { huntUid: "h1", puzzleId: 3, sheetUrl: null }, offerPicker: false }],
    ["A + rem", { override: null, match: A, remembered: rem }, { source: "remembered", target: null, offerPicker: false }],
    ["N + rem", { override: null, match: N, remembered: rem }, { source: "remembered", target: null, offerPicker: false }],
    ["A alone", { override: null, match: A, remembered: null }, { source: "none", target: null, offerPicker: true }],
    ["N alone", { override: null, match: N, remembered: null }, { source: "none", target: null, offerPicker: false }],
    // D1: an exact stored link beats an override for another puzzle, and everything after it.
    ["E + ov + rem", { override: ov, match: E, remembered: rem, url: E_URL }, { source: "exact", target: { huntUid: "h1", puzzleId: 1, sheetUrl: p1.sheet_url }, offerPicker: false }],
    ["E + general ov", { override: gen, match: E, remembered: null, url: E_URL }, { source: "exact", target: { huntUid: "h1", puzzleId: 1, sheetUrl: p1.sheet_url }, offerPicker: false }],
    // R-E: a general override beats a key match and the remembered tab.
    ["general ov + P + rem", { override: gen, match: P, remembered: rem, url: "https://s.ex/x" }, { source: "override", target: { huntUid: "h1", general: true }, offerPicker: false }],
    // R-B: the remembered tab applies only on the page it was opened or linked with.
    ["A + rem on its page", { override: null, match: A, remembered: remAt, url: REM_URL + "#p2" }, { source: "remembered", target: null, offerPicker: false }],
    ["A + rem elsewhere", { override: null, match: A, remembered: remAt, url: "https://s.ex/other" }, { source: "none", target: null, offerPicker: true }],
    ["N + rem elsewhere", { override: null, match: N, remembered: remAt, url: "https://s.ex/other" }, { source: "none", target: null, offerPicker: false }],
    ["A + 1.4.x rem (url null)", { override: null, match: A, remembered: { ...rem, url: null }, url: "https://s.ex/other" }, { source: "remembered", target: null, offerPicker: false }],
    // A link made while the tab's address was unreadable stores "": as unknown as null, not a page that never matches.
    ["A + rem linked unreadable (url \"\")", { override: null, match: A, remembered: { ...rem, url: "" }, url: "https://s.ex/other" }, { source: "remembered", target: null, offerPicker: false }],
  ])("%s", (_name, input, expected) => {
    expect(resolvePage(input)).toEqual(expected);
  });
});

describe("grantOfferFor", () => {
  const url = "https://www.puzzleboat.com/index.php?f=showPuzzle&id=RMPLV";
  it("offers an ungranted hunt site", () => {
    expect(grantOfferFor(table, url, [], new Set())).toBe("puzzleboat.com");
    expect(grantOfferFor(table, url, ["https://*.oot.ex/*"], new Set(["oot.ex"]))).toBe("puzzleboat.com");
  });
  it("offers nothing once the site is granted", () => {
    expect(grantOfferFor(table, url, ["https://*.puzzleboat.com/*"], new Set())).toBeNull();
    expect(grantOfferFor(table, url, ["https://*/*"], new Set())).toBeNull();
  });
  it("offers nothing for a dismissed site", () => {
    expect(grantOfferFor(table, url, [], new Set(["puzzleboat.com"]))).toBeNull();
  });
  it("offers nothing for a site no hunt lists", () => {
    expect(grantOfferFor(table, "https://elsewhere.com/p/1", [], new Set())).toBeNull();
    expect(grantOfferFor(table, "http://puzzleboat.com/p/1", [], new Set())).toBeNull();
    expect(grantOfferFor(null, url, [], new Set())).toBeNull();
  });
});

describe("pressContext", () => {
  const url = "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV";
  it("on a granted key page carries the match", () => {
    expect(pressContext(table, url, ["https://*.puzzleboat.com/*"], new Set())).toEqual({ granted: true, matched: { kind: "puzzle", puzzle_id: 1, key: "rmplv" }, grantSite: null });
  });
  it("on an ungranted hunt site carries the grant offer", () => {
    expect(pressContext(table, url, [], new Set())).toEqual({ granted: false, matched: null, grantSite: "puzzleboat.com" });
  });
  it("on a dismissed ungranted site carries neither", () => {
    expect(pressContext(table, url, [], new Set(["puzzleboat.com"]))).toEqual({ granted: false, matched: null, grantSite: null });
  });
  it("a right-clicked link's match is the link's, while the grant offer stays the tab's", () => {
    const other = "https://puzzleboat.com/index.php?f=showPuzzle&id=QWERT";
    const SITE = ["https://*.puzzleboat.com/*"];
    // On A's page, a link to B: the logged match is B's.
    expect(pressContext(table, url, SITE, new Set(), other)).toEqual({ granted: true, matched: { kind: "puzzle", puzzle_id: 2, key: "qwert" }, grantSite: null });
    // A link off the hunt site, pressed on a granted hunt page: not granted, no match.
    expect(pressContext(table, url, SITE, new Set(), "https://elsewhere.com/x")).toEqual({ granted: false, matched: null, grantSite: null });
    // A link to a granted hunt page, pressed on an ungranted page: the link's match, the tab's offer.
    expect(pressContext(table, "https://elsewhere.com/x", SITE, new Set(), url)).toEqual({ granted: true, matched: { kind: "puzzle", puzzle_id: 1, key: "rmplv" }, grantSite: null });
    // The tab on an ungranted listed site, the link to another site: the offer is the tab's site.
    expect(pressContext(table, url, [], new Set(), "https://elsewhere.com/x")).toEqual({ granted: false, matched: null, grantSite: "puzzleboat.com" });
  });
});

describe("an exact link several hunts hold (finding 20)", () => {
  const h = table.hunts[0];
  const LINK = "https://puzzleboat.com/x/rmplv";
  const two = { hunts: [
    { ...h, uid: "hA", puzzles: [{ id: 1, keys: [], url: LINK }] },
    { ...h, uid: "hB", puzzles: [{ id: 2, keys: [], url: LINK }] },
  ] };
  it("matchPage marks an exact match only the hunt made single", () => {
    expect(matchPage(two, LINK, { hunt: "hA" })).toMatchObject({ kind: "exact", huntUid: "hA", narrowed: true });
    expect(matchPage({ hunts: [two.hunts[0]] }, LINK, { hunt: "hA" }).narrowed).toBeUndefined();
  });
  it("resolvePage: an override stands on such a page; a link one hunt holds still outranks it", () => {
    const general = { huntUid: "hA", general: true, puzzleId: null, sheetUrl: null };
    expect(resolvePage({ override: general, match: matchPage(two, LINK, { hunt: "hA" }), url: LINK })).toMatchObject({ source: "override", target: { huntUid: "hA", general: true } });
    expect(resolvePage({ override: null, match: matchPage(two, LINK, { hunt: "hA" }), url: LINK })).toMatchObject({ source: "exact", target: { puzzleId: 1 } });
    expect(resolvePage({ override: general, match: matchPage({ hunts: [two.hunts[0]] }, LINK), url: LINK })).toMatchObject({ source: "exact", target: { puzzleId: 1 } });
  });
});

describe("judgeTab", () => {
  const SITE = ["https://*.puzzleboat.com/*"];
  const t = (url) => ({ id: 5, url });
  it("is null on a site that is not granted", () => {
    expect(judgeTab(t("https://puzzleboat.com/index.php?id=RMPLV"), { table, origins: [], override: null })).toBeNull();
  });
  it("names the key-matched puzzle", () => {
    expect(judgeTab(t("https://puzzleboat.com/index.php?id=RMPLV"), { table, origins: SITE, override: null })).toEqual({ puzzleId: 1, override: false, key: "rmplv", idKey: null }); // no stored link: no id key
  });
  it("names no puzzle for a group, ambiguous or unmatched page", () => {
    const oot = ["https://*.oot.ex/*"];
    expect(judgeTab(t("https://oot.ex/oot/younglink/hint.pdf"), { table, origins: oot, override: null })).toEqual({ puzzleId: null, override: false, key: null, idKey: null });
    expect(judgeTab(t("https://puzzleboat.com/rmplv/qwert"), { table, origins: SITE, override: null })).toEqual({ puzzleId: null, override: false, key: null, idKey: null });
    expect(judgeTab(t("https://puzzleboat.com/zzzzz"), { table, origins: SITE })).toEqual({ puzzleId: null, override: false, key: null, idKey: null });
  });
  it("is null on the dashboard's own origin, even when listed and granted", () => {
    const dash = { ...table, hunts: table.hunts.map((h) => ({ ...h, sites: [...(h.sites || []), "dash.example"] })) };
    const origins = [...SITE, "https://*.dash.example/*"];
    expect(judgeTab(t("https://dash.example/help/rmplv"), { table: dash, origins, override: null, dashboardOrigin: "https://dash.example" })).toBeNull();
    expect(judgeTab(t("https://puzzleboat.com/index.php?id=RMPLV"), { table: dash, origins, override: null, dashboardOrigin: "https://dash.example" })).toEqual({ puzzleId: 1, override: false, key: "rmplv", idKey: null });
  });
  it("an exact stored link names its puzzle", () => {
    const t2 = { hunts: [{ ...table.hunts[0], puzzles: [{ id: 1, keys: ["rmplv"] }, { id: 2, keys: ["qwert"], url: "https://puzzleboat.com/x/rmplv" }] }] };
    expect(judgeTab(t("https://puzzleboat.com/x/rmplv"), { table: t2, origins: SITE, override: null })).toEqual({ puzzleId: 2, override: false, key: null, idKey: null });
  });
  it("a general override names no puzzle and is kept as the solver's choice", () => {
    expect(judgeTab(t("https://puzzleboat.com/index.php?id=RMPLV"), { table, origins: SITE, override: { huntUid: "h1", general: true, puzzleId: null } })).toEqual({ puzzleId: null, override: true, key: null, idKey: null });
  });
  it("an override wins over the key", () => {
    expect(judgeTab(t("https://puzzleboat.com/index.php?id=RMPLV"), { table, origins: SITE, override: { huntUid: "h1", puzzleId: 2 } })).toEqual({ puzzleId: 2, override: true, key: null, idKey: null });
  });
  it("an exact link two hunts hold names the given hunt's puzzle, and none without one", () => {
    const h = table.hunts[0];
    const two = { hunts: [
      { ...h, uid: "hA", puzzles: [{ id: 1, keys: [], url: "https://puzzleboat.com/x/rmplv" }] },
      { ...h, uid: "hB", puzzles: [{ id: 2, keys: [], url: "https://puzzleboat.com/x/rmplv" }] },
    ] };
    const url = t("https://puzzleboat.com/x/rmplv");
    expect(judgeTab(url, { table: two, origins: SITE, override: null })).toEqual({ puzzleId: null, override: false, key: null, idKey: null });
    expect(judgeTab(url, { table: two, origins: SITE, override: null, hunt: "hA" })).toEqual({ puzzleId: 1, override: false, key: null, idKey: null });
    expect(judgeTab(url, { table: two, origins: SITE, override: null, hunt: "hB" })).toEqual({ puzzleId: 2, override: false, key: null, idKey: null });
  });
});

describe("pressContext follows the window's current hunt", () => {
  // Two hunts on one site with the same stored link: alone it is ambiguous; with the window's current
  // hunt (as refreshTab resolves it), it is that hunt's exact puzzle.
  const link = "https://pm.ex/puzzles/cherchez.pdf";
  const two = { hunts: [
    { uid: "h0", name: "Old", sites: ["pm.ex"], groups: [], puzzles: [{ id: 115, name: "C", keys: [], url: link }] },
    { uid: "h1", name: "New", sites: ["pm.ex"], groups: [], puzzles: [{ id: 15, name: "C", keys: [], url: link }] },
  ] };
  const SITE = ["https://*.pm.ex/*"];
  it("is ambiguous with no hunt, and the given hunt's exact puzzle with one", () => {
    expect(pressContext(two, link, SITE, new Set()).matched).toEqual({ kind: "ambiguous" });
    expect(pressContext(two, link, SITE, new Set(), null, "h1").matched).toEqual({ kind: "exact", puzzle_id: 15, narrowed: true });
    expect(pressContext(two, link, SITE, new Set(), null, "h0").matched).toEqual({ kind: "exact", puzzle_id: 115, narrowed: true });
  });
});

describe("targetForLookup", () => {
  const sheetA = "https://docs.google.com/spreadsheets/d/HSS/edit";
  const t = { hunts: [{ uid: "h1", sites: [], groups: [], puzzles: [
    { id: 1, keys: [], sheet_url: sheetA },
    { id: 2, keys: [], sheet_url: sheetA },
    { id: 3, keys: [], sheet_url: "https://docs.google.com/spreadsheets/d/HSS/edit#gid=33" },
    { id: 4, keys: [], sheet_url: null },
  ] }] };
  it("a sheet link two puzzles share is looked up by the puzzle's id", () => {
    expect(targetForLookup(t, { huntUid: "h1", puzzleId: 2, sheetUrl: sheetA })).toEqual({ huntUid: "h1", puzzleId: 2, sheetUrl: null });
    expect(targetForLookup(t, { huntUid: "h1", puzzleId: 1, sheetUrl: sheetA + "?usp=x" })).toEqual({ huntUid: "h1", puzzleId: 1, sheetUrl: null });
  });
  it("a sheet link only one puzzle has keeps its sheet; general and sheetless targets are unchanged", () => {
    const own = { huntUid: "h1", puzzleId: 3, sheetUrl: "https://docs.google.com/spreadsheets/d/HSS/edit#gid=33" };
    expect(targetForLookup(t, own)).toBe(own);
    const general = { huntUid: "h1", general: true };
    expect(targetForLookup(t, general)).toBe(general);
    const none = { huntUid: "h1", puzzleId: 4, sheetUrl: null };
    expect(targetForLookup(t, none)).toBe(none);
    expect(targetForLookup(t, null)).toBeNull();
    // A link no puzzle in the table has (an override from an older table) keeps its sheet.
    const stray = { huntUid: "h1", puzzleId: 9, sheetUrl: "https://docs.google.com/spreadsheets/d/ZZ/edit#gid=1" };
    expect(targetForLookup(t, stray)).toBe(stray);
  });
});

// Finding 16: a solved puzzle's other pages close on an "id key", a matched key that is not one of
// the puzzle name's own words. Bad Leads' stored link is its PDF; its HTML and solution pages carry
// only the code.
describe("judgeTab id key", () => {
  const SITE = ["https://*.puzzleboat.com/*"];
  const t = (url) => ({ id: 5, url });
  const pb = { hunts: [{ uid: "h1", name: "PB", sites: ["puzzleboat.com"],
    puzzles: [
      { id: 7, name: "Bad Leads", keys: ["fzghg", "leads"], url: "https://puzzleboat.com/puzzles/pba_bad_leads_fzghg.pdf" },
      { id: 8, name: "Twins", keys: ["gfvzi", "twins"], url: "https://puzzleboat.com/puzzles/pba_twins_gfvzi.pdf" },
      { id: 9, name: "Café Night", keys: ["cafe", "rmplv"], url: "" },
    ],
    groups: [{ id: 20, name: "Flight", target_puzzle_id: 8, keys: ["flight"] }] }] };
  const judge = (url, override = null) => judgeTab(t(url), { table: pb, origins: SITE, override });
  it("reports a code that is not a word of the puzzle's name as its id key", () => {
    expect(judge("https://puzzleboat.com/index.php?f=showPuzzle&id=FZGHG")).toEqual({ puzzleId: 7, override: false, key: "fzghg", idKey: "fzghg" });
  });
  it("a key that is a word of the name (tokenised as URLs are: accents folded) is not an id key", () => {
    expect(judge("https://puzzleboat.com/leads/rules.html")).toEqual({ puzzleId: 7, override: false, key: "leads", idKey: null });
    expect(judge("https://puzzleboat.com/x/cafe")).toEqual({ puzzleId: 9, override: false, key: "cafe", idKey: null });
  });
  it("looks at every key the page holds, not only the first that matched", () => {
    expect(judge("https://puzzleboat.com/leads/solution/fzghg.html")).toEqual({ puzzleId: 7, override: false, key: "leads", idKey: "fzghg" });
  });
  it("an ambiguous, group or overridden page has no id key", () => {
    expect(judge("https://puzzleboat.com/fzghg/gfvzi")).toEqual({ puzzleId: null, override: false, key: null, idKey: null });
    expect(judge("https://puzzleboat.com/flight/hint")).toEqual({ puzzleId: null, override: false, key: null, idKey: null });
    expect(judge("https://puzzleboat.com/index.php?f=showPuzzle&id=FZGHG", { huntUid: "h1", puzzleId: 8 })).toEqual({ puzzleId: 8, override: true, key: null, idKey: null });
  });
});

// Review fix: an id key must sit in an id position (the last path segment, less its extension, or a
// query value) on both the page and the puzzle's stored link, so a folder, year or extension key never
// closes unrelated pages.
describe("idTokens", () => {
  it("is the last path segment without its extension, plus query values (not names)", () => {
    expect(idTokens("https://puzzleboat.com/index.php?f=showPuzzle&id=FZGHG")).toEqual(["index", "showpuzzle", "fzghg"]);
    expect(idTokens("https://puzzleboat.com/puzzles/pba_bad_leads_fzghg.pdf")).toEqual(["pba", "bad", "leads", "fzghg"]);
    expect(idTokens("https://h.ex/puzzles/2026/")).toEqual(["2026"]);
    expect(idTokens("https://h.ex/a/b.c.html?x=1#y")).toEqual(["b", "c", "1"]);
    expect(idTokens("https://h.ex/")).toEqual([]);
    expect(idTokens("nonsense")).toEqual([]);
  });
});

describe("judgeTab id key needs an id position on the page and the stored link", () => {
  const SITE = ["https://*.h.ex/*"];
  const t = (url) => ({ id: 5, url });
  const probe = { hunts: [{ uid: "h1", name: "H", sites: ["h.ex"], groups: [], puzzles: [
    { id: 1, name: "Foo", keys: ["2026", "puzzles", "pdf"], url: "https://h.ex/puzzles/2026/foo.pdf" },
    { id: 2, name: "Bar", keys: ["bar"], url: "https://h.ex/puzzle/bar" },
    { id: 3, name: "Bazz", keys: ["bazz"], url: "https://h.ex/puzzle/bazz" },
  ] }] };
  it("a folder, year or extension key is no id key", () => {
    for (const u of ["https://h.ex/puzzles", "https://h.ex/puzzles/2026/", "https://h.ex/rules.pdf", "https://h.ex/news/2026-05-01"]) {
      const g = judgeTab(t(u), { table: probe, origins: SITE, override: null });
      expect(g.puzzleId, u).toBe(1);
      expect(g.idKey, u).toBeNull();
    }
  });
  it("a code in an id position on both still is", () => {
    const pb = (url) => ({ hunts: [{ uid: "h1", name: "PB", sites: ["puzzleboat.com"], groups: [], puzzles: [
      { id: 7, name: "Bad Leads", keys: ["rmplv", "fzghg", "leads"], url } ] }] });
    const P = ["https://*.puzzleboat.com/*"];
    expect(judgeTab(t("https://puzzleboat.com/index.php?f=showPuzzle&id=FZGHG"), { table: pb("https://puzzleboat.com/puzzles/pba_bad_leads_fzghg.pdf"), origins: P }).idKey).toBe("fzghg");
    expect(judgeTab(t("https://puzzleboat.com/solutions/leads_rmplv.html"), { table: pb("https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV"), origins: P }).idKey).toBe("rmplv");
    // The code only in a folder of the page is not an id position.
    expect(judgeTab(t("https://puzzleboat.com/rmplv/rules.html"), { table: pb("https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV"), origins: P }).idKey).toBeNull();
  });
});

// The server's page_url_key (bot/utils/urls.py) must agree with normalisePageUrl on these, or a link
// stored with a space or an accent can never be moved (tests/test_share_url_with_teams.py reads them too).
describe("normalisePageUrl: vectors shared with the server", () => {
  const vectors = JSON.parse(readFileSync(new URL("./fixtures/page-url-vectors.json", import.meta.url), "utf8"));
  it("gives each vector's key", () => {
    expect(vectors.length).toBeGreaterThanOrEqual(10);
    expect(vectors.map((v) => normalisePageUrl(v.url))).toEqual(vectors.map((v) => v.key));
  });
});

describe("huntOfSheet / hiddenByHunt: on the current hunt's own site only its chat shows", () => {
  const t = { hunts: [
    { uid: "a", sites: ["s.ex"], puzzles: [{ id: 1, sheet_url: "https://docs.google.com/spreadsheets/d/AAA/edit#gid=0" }] },
    { uid: "b", sites: ["s.ex", "t.ex"], puzzles: [{ id: 2, sheet_url: "https://docs.google.com/spreadsheets/d/BBB/edit#gid=0" }, { id: 3, sheet_url: null }] },
  ] };
  it("names the hunt holding a puzzle on that spreadsheet", () => {
    expect(huntOfSheet(t, "BBB")).toBe("b");
    expect(huntOfSheet(t, "AAA")).toBe("a");
    expect(huntOfSheet(t, "ZZZ")).toBeNull();
    expect(huntOfSheet(t, undefined)).toBeNull();
  });
  it("hides another hunt's chat only on a site the current hunt lists", () => {
    expect(hiddenByHunt(t, "a", "b", "https://s.ex/p")).toBe(true);
    expect(hiddenByHunt(t, "b", "a", "https://s.ex/p")).toBe(true);
    expect(hiddenByHunt(t, "a", "b", "https://t.ex/p")).toBe(false); // a does not list t.ex
    expect(hiddenByHunt(t, "a", "a", "https://s.ex/p")).toBe(false); // its own
    expect(hiddenByHunt(t, null, "b", "https://s.ex/p")).toBe(false); // no current hunt
    expect(hiddenByHunt(t, "a", null, "https://s.ex/p")).toBe(false); // hunt unknown: cannot tell
    expect(hiddenByHunt(t, "gone", "b", "https://s.ex/p")).toBe(false); // a hunt no longer listed
    expect(hiddenByHunt(t, "a", "b", "")).toBe(false);
  });
});

describe("a group's own page", () => {
  const PAGE = "https://hunt.example/rounds/garden";
  const puzzle = (id, url = "", more = {}) => ({ id, name: "P" + id, keys: [], url, sheet_url: null, solved: false, ...more });
  const hunt = (uid, groups, puzzles = [puzzle(1, PAGE + "/"), puzzle(2, "https://hunt.example/p/two")]) => ({ uid, name: uid, sites: ["hunt.example"], puzzles, groups });
  const garden = { id: 10, name: "Garden", target_puzzle_id: 2, keys: [], url: PAGE };
  const one = { hunts: [hunt("h1", [garden])] };
  const two = { hunts: [hunt("h1", [garden]), hunt("h2", [{ ...garden, id: 20, name: "Garden B" }], [])] };

  it("beats a puzzle's link to the same page", () => {
    const m = matchPage(one, PAGE);
    expect(m.kind).toBe("group_page");
    expect(m.group.id).toBe(10);
    expect(m.puzzle).toBeNull();
    expect(resolvePage({ match: m, url: PAGE })).toEqual({ source: "group", target: { huntUid: "h1", groupId: 10 }, offerPicker: false });
    expect(matchPage(one, "https://hunt.example/p/two").kind).toBe("exact");
  });
  it("needs no target puzzle, and a group with no link is as before", () => {
    expect(matchPage({ hunts: [hunt("h1", [{ id: 11, name: "New", target_puzzle_id: null, keys: [], url: PAGE }], [])] }, PAGE).group.id).toBe(11);
    expect(matchPage({ hunts: [hunt("h1", [{ id: 11, name: "New", target_puzzle_id: null, keys: [], url: "" }])] }, PAGE).kind).toBe("exact");
  });
  it("held by two teams' copies, follows the current hunt", () => {
    expect(matchPage(two, PAGE).kind).toBe("ambiguous");
    const m = matchPage(two, PAGE, { hunt: "h2" });
    expect([m.kind, m.group.id, m.narrowed]).toEqual(["group_page", 20, true]);
  });
  it("yields to Show its chat here, for a puzzle or another group", () => {
    const match = matchPage(one, PAGE);
    expect(resolvePage({ match, url: PAGE, override: { huntUid: "h1", puzzleId: 1, sheetUrl: null } })).toMatchObject({ source: "override", target: { puzzleId: 1 } });
    expect(resolvePage({ match, url: PAGE, override: { huntUid: "h1", groupId: 12 } })).toEqual({ source: "override", target: { huntUid: "h1", groupId: 12 }, offerPicker: false });
  });
  it("names no puzzle for Close solved, whatever was chosen there", () => {
    const ctx = { table: one, origins: ["https://*.hunt.example/*"] };
    for (const override of [null, { huntUid: "h1", puzzleId: 1 }]) {
      expect(judgeTab({ url: PAGE }, { ...ctx, override })).toMatchObject({ puzzleId: null, group: true });
    }
  });
  it("groupPageOf finds it on any site, for the hunt that is current", () => {
    expect(groupPageOf(one, PAGE + "/#top")).toEqual({ huntUid: "h1", groupId: 10, name: "Garden" });
    expect(groupPageOf(two, PAGE)).toBeNull();
    expect(groupPageOf(two, PAGE, "h2")).toEqual({ huntUid: "h2", groupId: 20, name: "Garden B" });
    expect(groupPageOf(one, "")).toBeNull();
    // The current hunt lists the site and does not know the page: never another hunt's.
    expect(groupPageOf({ hunts: [hunt("h1", [garden]), hunt("h3", [], [])] }, PAGE, "h3")).toBeNull();
  });
  it("linkedTo names what a page is linked to: the group, else the puzzle, never a key match", () => {
    expect(linkedTo(one, PAGE)).toEqual({ name: "Garden", huntUid: "h1", groupId: 10 });
    expect(linkedTo(one, "https://hunt.example/p/two")).toEqual({ name: "P2", huntUid: "h1", puzzleId: 2, sheetUrl: null });
    const keyed = { hunts: [hunt("h1", [], [puzzle(3, "https://hunt.example/p/three", { keys: ["three"] })])] };
    expect(linkedTo(keyed, "https://hunt.example/other/three")).toBeNull();
    expect(linkedTo({ hunts: [hunt("h1", [], [puzzle(1, PAGE), puzzle(2, PAGE)])] }, PAGE)).toBeNull();
  });
});

describe("applyLink", () => {
  const before = () => ({ origin: "o", hunts: [
    { uid: "h1", sites: ["x.example"], puzzles: [{ id: 1, name: "A", url: "https://x.example/a", keys: ["a"] }, { id: 2, name: "B", url: "", keys: [] }], groups: [{ id: 10, name: "G", url: "", keys: [] }, { id: 11, name: "H", url: "https://x.example/r", keys: [] }] },
    { uid: "h2", sites: ["x.example"], puzzles: [{ id: 1, name: "A", url: "https://x.example/a", keys: [] }], groups: [] },
  ] });
  const urls = (t) => t.hunts[0].puzzles.map((p) => p.url);
  it("writes a puzzle's link, moving it from the puzzle that had it, in that hunt alone", () => {
    const table = before();
    const out = applyLink(table, { huntUid: "h1", puzzleId: 2, url: "https://x.example/a", clearPuzzleIds: [1] });
    expect(urls(out)).toEqual(["", "https://x.example/a"]);
    expect(out.hunts[1]).toEqual(table.hunts[1]);
    expect(out.origin).toBe("o");
    expect(table).toEqual(before());
  });
  it("writes and moves a group's link, and removes one", () => {
    const out = applyLink(before(), { huntUid: "h1", groupId: 10, url: "https://x.example/r", clearGroupIds: [11] });
    expect(out.hunts[0].groups.map((g) => g.url)).toEqual(["https://x.example/r", ""]);
    expect(urls(out)).toEqual(["https://x.example/a", ""]);
    expect(urls(applyLink(before(), { huntUid: "h1", puzzleId: 1, url: "" }))).toEqual(["", ""]);
  });
  it("adds a puzzle or group newer than the table, and leaves an unknown hunt alone", () => {
    const out = applyLink(before(), { huntUid: "h1", puzzleId: 9, url: "https://x.example/n", name: "New", sheetUrl: "s" });
    expect(out.hunts[0].puzzles.at(-1)).toEqual({ id: 9, name: "New", url: "https://x.example/n", sheet_url: "s", keys: [], solved: false });
    const g = applyLink(before(), { huntUid: "h1", groupId: 19, url: "https://x.example/n", name: "New" });
    expect(g.hunts[0].groups.at(-1)).toEqual({ id: 19, name: "New", url: "https://x.example/n", target_puzzle_id: null, keys: [] });
    expect(applyLink(before(), { huntUid: "zz", puzzleId: 1, url: "u" })).toEqual(before());
  });
});
