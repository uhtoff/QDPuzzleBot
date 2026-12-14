import { describe, it, expect } from "vitest";
import { createRegistry } from "../src/lib/registry.js";

const p = (id, spreadsheetId, channel_id = null, extra = {}) => ({ id, name: "P" + id, solved: false, channel_id, spreadsheetId, ...extra });

describe("registry", () => {
  it("sets, gets and deletes", () => {
    const r = createRegistry();
    r.set(1, p(10, "s1"));
    expect(r.get(1).id).toBe(10);
    r.delete(1);
    expect(r.get(1)).toBeUndefined();
  });
  it("findBySpreadsheet matches only the stored spreadsheet", () => {
    const r = createRegistry();
    r.set(1, p(10, "s1"));
    r.set(2, p(11, "s2"));
    expect(r.findBySpreadsheet("s2")).toBe(2);
    expect(r.findBySpreadsheet("s1")).toBe(1);
    expect(r.findBySpreadsheet("nope")).toBeNull();
  });
  it("tabsForChannel returns every tab on that channel", () => {
    const r = createRegistry();
    r.set(1, p(10, "s1", "c1"));
    r.set(2, p(11, "s2", "c2"));
    r.set(3, p(10, "s1", "c1"));
    expect(r.tabsForChannel("c1")).toEqual([1, 3]);
    expect(r.tabsForChannel("zzz")).toEqual([]);
  });
  it("update merges into every entry for that puzzle id, and solvedTabs follows", () => {
    const r = createRegistry();
    r.set(1, p(10, "s1"));
    r.set(2, p(11, "s2"));
    r.set(3, p(10, "s1"));
    expect(r.solvedTabs()).toEqual([]);
    r.update(10, { solved: true });
    expect(r.solvedTabs()).toEqual([1, 3]);
    expect(r.get(1).name).toBe("P10");
    expect(r.get(2).solved).toBe(false);
  });
});

describe("registry persistence", () => {
  it("entries() returns serialisable pairs and createRegistry(initial) restores them", () => {
    const r = createRegistry();
    r.set(1, p(10, "s1"));
    r.set(2, p(11, "s2"));
    const round = JSON.parse(JSON.stringify(r.entries()));
    expect(round).toEqual([[1, p(10, "s1")], [2, p(11, "s2")]]);
    const r2 = createRegistry(round);
    expect(r2.get(2).id).toBe(11);
    expect(r2.findBySpreadsheet("s1")).toBe(1);
    expect(createRegistry().entries()).toEqual([]);
  });

  describe("reuseTarget for the hunt's own spreadsheet", () => {
    const hs = (ss, gid) => ({ id: null, name: "Hunt (general)", hunt_chat: true, hunt_sheet: true, sheet_mode: null, channel_id: "g", spreadsheetId: ss, gid });
    const tp = (id, ss, gid) => p(id, ss, "c" + id, { sheet_mode: "tabs", gid });
    it("finds another hunt-sheet tab of the same spreadsheet", () => {
      const r = createRegistry();
      r.set(1, hs("H", 100));
      r.set(2, hs("H", 200));
      expect(r.reuseTarget(2, "H", 3)).toBe(1);
      expect(r.findHuntSheetTab("H", 1)).toBe(2);
    });
    it("never folds a hunt-sheet link into a puzzle tab on the same spreadsheet", () => {
      const r = createRegistry();
      r.set(1, tp(10, "H", 5));
      r.set(2, hs("H", 100));
      expect(r.reuseTarget(2, "H", 3)).toBeNull();
      expect(r.findHuntSheetTab("H")).toBe(2);
    });
    it("never folds a puzzle tab into a hunt-sheet tab of the same spreadsheet", () => {
      const r = createRegistry();
      r.set(1, hs("H", 100));
      r.set(2, tp(10, "H", 5));
      expect(r.reuseTarget(2, "H", 3)).toBeNull();
    });
    it("ignores other spreadsheets, hunt pages, and files-mode lookups", () => {
      const r = createRegistry();
      r.set(1, hs("OTHER", 100));
      r.set(2, { ...hs("H", 100), page: true });
      r.set(3, hs("H", 200));
      expect(r.reuseTarget(3, "H", 3)).toBeNull();
      expect(r.findFilesTab("H")).toBeNull();
    });
    it("is null for the only tab in its window", () => {
      const r = createRegistry();
      r.set(1, hs("H", 100));
      r.set(2, hs("H", 200));
      expect(r.reuseTarget(2, "H", 1)).toBeNull();
    });
  });

  describe("reuseTarget", () => {
    const f = (id, ss) => p(id, ss, null, { sheet_mode: "files" });
    it("returns the other tab holding the same files-mode spreadsheet", () => {
      const r = createRegistry();
      r.set(1, f(10, "s1"));
      r.set(2, f(11, "s2"));
      r.set(3, f(10, "s1"));
      expect(r.reuseTarget(3, "s1", 2)).toBe(1);
      expect(r.reuseTarget(1, "s1", 2)).toBe(3);
    });
    it("is null for the only tab in a window", () => {
      const r = createRegistry();
      r.set(1, f(10, "s1"));
      r.set(3, f(10, "s1"));
      expect(r.reuseTarget(3, "s1", 1)).toBeNull();
    });
    it("is null for the same tab, an unknown sheet, or tabs-mode puzzles", () => {
      const r = createRegistry();
      r.set(1, f(10, "s1"));
      expect(r.reuseTarget(1, "s1", 3)).toBeNull();
      expect(r.reuseTarget(9, "nope", 3)).toBeNull();
    });
    it("a tabs-mode puzzle folds only into a tab on the same gid", () => {
      const t = (id, gid) => p(id, "s1", null, { sheet_mode: "tabs", gid });
      const r = createRegistry();
      r.set(1, t(10, 7));
      r.set(2, t(11, 8));
      r.set(3, t(10, 7));
      expect(r.reuseTarget(3, "s1", 3)).toBe(1); // same gid
      r.set(4, t(12, 9));
      expect(r.reuseTarget(4, "s1", 3)).toBeNull(); // no tab on gid 9
      r.set(5, t(10, null));
      expect(r.reuseTarget(5, "s1", 3)).toBeNull(); // no gid: never folds
      r.set(6, t(13, null));
      expect(r.reuseTarget(6, "s1", 3)).toBeNull(); // nor into another gid-less tab
      expect(r.reuseTarget(3, "s1", 1)).toBeNull(); // only tab in its window
    });
    it("tabs-mode puzzles and hunt-sheet tabs of one spreadsheet never fold into each other", () => {
      const r = createRegistry();
      r.set(1, { spreadsheetId: "s1", gid: 5, hunt_sheet: true });
      r.set(2, p(10, "s1", null, { sheet_mode: "tabs", gid: 5 }));
      expect(r.reuseTarget(2, "s1", 3)).toBeNull();
      r.set(3, { spreadsheetId: "s1", gid: 7, hunt_sheet: true });
      r.set(4, p(11, "s1", null, { sheet_mode: "tabs", gid: 7 }));
      expect(r.reuseTarget(3, "s1", 3)).toBe(1); // hunt-sheet into hunt-sheet, as today
    });
    it("findTabsTab never picks a puzzle-page tab", () => {
      const r = createRegistry();
      r.set(6, { ...p(10, "s1", null, { sheet_mode: "tabs", gid: 7 }), page: true });
      expect(r.findTabsTab("s1", 7)).toBeNull();
    });
    it("findFilesTab ignores tabs-mode entries and the excluded tab", () => {
      const r = createRegistry();
      r.set(1, p(10, "s1", null, { sheet_mode: "tabs" }));
      r.set(2, f(11, "s2"));
      expect(r.findFilesTab("s1")).toBeNull();
      expect(r.findFilesTab("s2")).toBe(2);
      expect(r.findFilesTab("s2", 2)).toBeNull();
    });
    it("never picks or reuses a puzzle-page tab as its sheet", () => {
      const r = createRegistry();
      r.set(5, f(10, "s1")); // the sheet
      r.set(6, { ...f(10, "s1"), page: true }); // its hunt page, opened by the extension
      expect(r.findFilesTab("s1", 5)).toBeNull();
      expect(r.findFilesTab("s1")).toBe(5);
      expect(r.reuseTarget(6, "s1", 3)).toBeNull(); // the page is not a duplicate sheet
      const pageFirst = createRegistry();
      pageFirst.set(6, { ...f(10, "s1"), page: true });
      pageFirst.set(5, f(10, "s1"));
      expect(pageFirst.reuseTarget(5, "s1", 3)).toBeNull(); // the sheet is not a duplicate of the page
      expect(pageFirst.findFilesTab("s1")).toBe(5);
    });
  });
});
