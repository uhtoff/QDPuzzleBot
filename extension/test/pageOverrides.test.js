import { describe, it, expect } from "vitest";
import { createPageOverrides } from "../src/lib/pageOverrides.js";

const X = "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV";
const Y = "https://puzzleboat.com/index.php?f=showPuzzle&id=QWERT";
const T3 = { huntUid: "h1", puzzleId: 3, sheetUrl: "https://docs.google.com/spreadsheets/d/P3SS/edit#gid=0" };
const T4 = { huntUid: "h1", puzzleId: 4, sheetUrl: null };

describe("pageOverrides", () => {
  it("keeps a general (hunt chat) target, round trip included", () => {
    const o = createPageOverrides();
    o.set(7, X, { huntUid: "h1", general: true });
    expect(o.get(7, X)).toEqual({ huntUid: "h1", puzzleId: null, sheetUrl: null, general: true });
    expect(createPageOverrides(o.entries()).get(7, X).general).toBe(true);
    o.set(7, Y, T3);
    expect(o.get(7, Y)).not.toHaveProperty("general");
  });
  it("set then get the same URL, and its trailing-slash and fragment forms", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    expect(o.get(7, X)).toEqual(T3);
    const page = "https://oot.example/rounds/younglink";
    o.set(7, page, T4);
    expect(o.get(7, page + "/")).toEqual(T4);
    expect(o.get(7, X + "#frag")).toEqual(T3);
    expect(o.get(7, page + "/#frag")).toEqual(T4);
  });

  it("an override for one URL is not returned for another URL in the same tab", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    expect(o.get(7, Y)).toBeNull();
  });

  it("another tab does not see it", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    expect(o.get(8, X)).toBeNull();
  });

  it("a later set for the same page replaces the earlier one, and pages keep their own", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    o.set(7, Y, T4);
    o.set(7, X + "#again", T4);
    expect(o.get(7, X)).toEqual(T4);
    expect(o.get(7, Y)).toEqual(T4);
  });

  it("dropTab forgets every page of that tab only", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    o.set(7, Y, T4);
    o.set(8, X, T4);
    o.dropTab(7);
    expect(o.get(7, X)).toBeNull();
    expect(o.get(7, Y)).toBeNull();
    expect(o.get(8, X)).toEqual(T4);
  });

  it("replace moves a tab's overrides to the new id", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    expect(o.replace(7, 9)).toBe(true);
    expect(o.get(7, X)).toBeNull();
    expect(o.get(9, X)).toEqual(T3);
    expect(o.replace(7, 10)).toBe(false);
  });

  it("entries round-trips through createPageOverrides(entries)", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    o.set(7, Y, T4);
    o.set(8, Y, T3);
    const rebuilt = createPageOverrides(JSON.parse(JSON.stringify(o.entries())));
    expect(rebuilt.get(7, X)).toEqual(T3);
    expect(rebuilt.get(7, Y)).toEqual(T4);
    expect(rebuilt.get(8, Y)).toEqual(T3);
    expect(rebuilt.get(8, X)).toBeNull();
    expect(rebuilt.entries()).toEqual(o.entries());
  });

  it("returns copies, so a caller cannot change what is stored", () => {
    const o = createPageOverrides();
    o.set(7, X, { ...T3 });
    o.get(7, X).puzzleId = 99;
    expect(o.get(7, X).puzzleId).toBe(3);
  });

  it("ignores an unreadable URL", () => {
    const o = createPageOverrides();
    o.set(7, "not a url", T3);
    expect(o.get(7, "not a url")).toBeNull();
    expect(o.entries()).toEqual([]);
  });
});

describe("pageOverrides.delete", () => {
  it("drops one page's override (any form of its URL) and leaves the tab's others", () => {
    const o = createPageOverrides();
    o.set(7, X, T3);
    o.set(7, Y, T4);
    o.set(8, X, T4);
    expect(o.delete(7, X + "#top")).toBe(true);
    expect(o.get(7, X)).toBeNull();
    expect(o.get(7, Y)).toEqual(T4);
    expect(o.get(8, X)).toEqual(T4);
    expect(o.delete(7, X)).toBe(false); // already gone
    expect(o.entries()).toEqual([[7, [[expect.any(String), T4]]], [8, [[expect.any(String), T4]]]]);
  });
});

describe("a group as the choice", () => {
  it("keeps the group through set, get and a restart", () => {
    const o = createPageOverrides();
    o.set(7, "https://hunt.example/r", { huntUid: "h1", groupId: 10 });
    expect(o.get(7, "https://hunt.example/r")).toEqual({ huntUid: "h1", puzzleId: null, sheetUrl: null, groupId: 10 });
    expect(createPageOverrides(JSON.parse(JSON.stringify(o.entries()))).get(7, "https://hunt.example/r").groupId).toBe(10);
  });
});
