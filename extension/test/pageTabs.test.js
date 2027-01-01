import { describe, it, expect } from "vitest";
import { createPageTabs, pageTabsFor } from "../src/lib/pageTabs.js";

describe("pageTabs", () => {
  it("add then entries round-trips through createPageTabs(entries)", () => {
    const p = createPageTabs();
    p.add(7, { spreadsheetId: "A", gid: 3 });
    const rebuilt = createPageTabs(p.entries());
    expect(pageTabsFor(rebuilt.entries(), "A", 3)).toEqual([7]);
  });

  it("get returns the remembered sheet, or null", () => {
    const p = createPageTabs();
    p.add(7, { spreadsheetId: "A", gid: 3 });
    expect(p.get(7)).toEqual({ spreadsheetId: "A", gid: 3, url: null });
    expect(p.get(8)).toBeNull();
  });

  it("remove forgets the tab", () => {
    const p = createPageTabs();
    p.add(7, { spreadsheetId: "A", gid: 3 });
    expect(p.remove(7)).toBe(true);
    expect(pageTabsFor(p.entries(), "A", 3)).toEqual([]);
    expect(p.remove(7)).toBe(false);
  });

  it("replace moves the record", () => {
    const p = createPageTabs();
    p.add(7, { spreadsheetId: "A", gid: 3 });
    expect(p.replace(7, 9)).toBe(true);
    expect(pageTabsFor(p.entries(), "A", 3)).toEqual([9]);
    expect(p.replace(7, 11)).toBe(false);
  });

  it("sheets dedupes and keeps gid apart", () => {
    const p = createPageTabs();
    p.add(1, { spreadsheetId: "A", gid: 3 });
    p.add(2, { spreadsheetId: "A", gid: 3 });
    p.add(3, { spreadsheetId: "A", gid: 4 });
    p.add(4, { spreadsheetId: "B", gid: null });
    expect(p.sheets()).toHaveLength(3);
    expect(pageTabsFor(p.entries(), "A", 3)).toEqual([1, 2]);
    expect(pageTabsFor(p.entries(), "B", null)).toEqual([4]);
  });

  it("keeps the URL the page was opened with through entries, and null for a 1.4.x entry", () => {
    const p = createPageTabs();
    p.add(7, { spreadsheetId: "A", gid: 3 }, "https://h.ex/p");
    p.add(8, { spreadsheetId: "B", gid: null });
    const rebuilt = createPageTabs(p.entries());
    expect(rebuilt.get(7)).toEqual({ spreadsheetId: "A", gid: 3, url: "https://h.ex/p" });
    expect(rebuilt.get(8)).toEqual({ spreadsheetId: "B", gid: null, url: null });
    const old = createPageTabs([[9, { spreadsheetId: "C", gid: "0" }]]);
    expect(old.get(9)).toEqual({ spreadsheetId: "C", gid: "0", url: null });
    expect(old.entries()).toEqual([[9, { spreadsheetId: "C", gid: "0", url: null }]]);
  });
});

describe("a page linked to something with no sheet", () => {
  it("remembers a group, and a puzzle with no sheet, and offers Close solved no sheet for them", () => {
    const p = createPageTabs();
    p.add(1, null, "https://x.example/r", { huntUid: "h1", groupId: 10 });
    p.add(2, null, "https://x.example/p", { huntUid: "h1", puzzleId: 4 });
    p.add(3, { spreadsheetId: "A", gid: 3 }, "https://x.example/a");
    const back = createPageTabs(JSON.parse(JSON.stringify(p.entries())));
    expect(back.get(1)).toEqual({ spreadsheetId: null, gid: null, url: "https://x.example/r", target: { huntUid: "h1", groupId: 10 } });
    expect(back.get(2).target).toEqual({ huntUid: "h1", puzzleId: 4 });
    expect(back.get(3)).not.toHaveProperty("target");
    expect(back.sheets()).toEqual([{ spreadsheetId: "A", gid: 3 }]);
  });
});
