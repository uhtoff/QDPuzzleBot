import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { urlTokens, siteOf, normalisePageUrl, siteOrigin, isSiteGranted, matchPage, matchedForLog, huntSiteRows, PAGE_KEYS_PATH, PAGE_FEEDBACK_PATH } from "../src/lib/pageKeys.js";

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
      { site: "puzzleboat.com", hunts: ["A — X", "B"], granted: false },
      { site: "zed.ex", hunts: ["A — X"], granted: true },
    ]);
  });
});
