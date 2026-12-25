import { describe, it, expect } from "vitest";
import { LEFT_WINDOW_MS, leftAddress, movedAddresses, movedTarget, movedTargetAfterHop, tabsOfPuzzles } from "../src/lib/movedTab.js";

const OLD = "https://docs.google.com/spreadsheets/d/OLD/edit#gid=11";
const NEW = "https://docs.google.com/spreadsheets/d/NEW/edit#gid=1011";
const asked = { spreadsheetId: "OLD", gid: 11 };
const moved = { moved: true, moved_to: NEW, puzzle: { id: 1 } };

describe("movedTarget", () => {
  it("sends a tab that is still on the old address to the new one", () => {
    expect(movedTarget({ res: moved, asked, currentUrl: OLD })).toBe(NEW);
  });
  it("works for an address with no gid", () => {
    const bare = "https://docs.google.com/spreadsheets/d/OLD/edit";
    expect(movedTarget({ res: moved, asked: { spreadsheetId: "OLD", gid: null }, currentUrl: bare })).toBe(NEW);
  });
  it("leaves a tab that has gone to another spreadsheet", () => {
    expect(movedTarget({ res: moved, asked, currentUrl: "https://docs.google.com/spreadsheets/d/OTHER/edit#gid=11" })).toBeNull();
  });
  it("leaves a tab that now shows another sheet of the same spreadsheet", () => {
    expect(movedTarget({ res: moved, asked, currentUrl: "https://docs.google.com/spreadsheets/d/OLD/edit#gid=7" })).toBeNull();
  });
  it("leaves a tab that is no longer on a sheet, or has no readable address", () => {
    expect(movedTarget({ res: moved, asked, currentUrl: "https://example.com/" })).toBeNull();
    expect(movedTarget({ res: moved, asked, currentUrl: undefined })).toBeNull();
  });
  it("does nothing for an ordinary answer", () => {
    expect(movedTarget({ res: { puzzle: { id: 1 } }, asked, currentUrl: OLD })).toBeNull();
    expect(movedTarget({ res: { moved: "yes", moved_to: NEW }, asked, currentUrl: OLD })).toBeNull();
    expect(movedTarget({ res: null, asked, currentUrl: OLD })).toBeNull();
  });
  it("does nothing when the new place is missing or is not a sheet", () => {
    expect(movedTarget({ res: { moved: true, moved_to: null }, asked, currentUrl: OLD })).toBeNull();
    expect(movedTarget({ res: { moved: true, moved_to: "https://evil.example/x" }, asked, currentUrl: OLD })).toBeNull();
    expect(movedTarget({ res: { moved: true, moved_to: "javascript:alert(1)" }, asked, currentUrl: OLD })).toBeNull();
  });
  it("never sends a tab to the address it is already on", () => {
    expect(movedTarget({ res: { moved: true, moved_to: OLD }, asked, currentUrl: OLD })).toBeNull();
  });
});

describe("tabsOfPuzzles", () => {
  const entries = [
    [1, { id: 10, spreadsheetId: "A", sheet_mode: "files" }],
    [2, { id: 11, spreadsheetId: "B", sheet_mode: "tabs", gid: 5 }],
    [3, { id: 10, spreadsheetId: "A", page: true }],
    [4, { id: 10, drawer: true }],
    [5, { id: null, spreadsheetId: "H", hunt_sheet: true }],
    [6, { id: 12, spreadsheetId: "C" }],
    [7, { id: 10, spreadsheetId: "A2" }],
  ];
  it("picks the sheet tabs of the named puzzles only", () => {
    expect(tabsOfPuzzles(entries, [10, 11])).toEqual([1, 2, 7]);
  });
  it("leaves out page tabs, drawers and hunt-sheet tabs", () => {
    expect(tabsOfPuzzles(entries, [10])).toEqual([1, 7]);
    expect(tabsOfPuzzles(entries, [null])).toEqual([]);
  });
  it("is empty for no puzzles or a malformed list", () => {
    expect(tabsOfPuzzles(entries, [])).toEqual([]);
    expect(tabsOfPuzzles(entries, undefined)).toEqual([]);
  });
});

describe("a tab that left a shared spreadsheet", () => {
  const SHEET = (gid) => `https://docs.google.com/spreadsheets/d/LIVE/edit#gid=${gid}`;
  const kid = { id: 7, spreadsheetId: "LIVE", gid: 11 };

  it("remembers the puzzle address a tab left inside the same spreadsheet", () => {
    expect(leftAddress(kid, { spreadsheetId: "LIVE", gid: 12 }, 1000)).toEqual({ spreadsheetId: "LIVE", gid: 11, id: 7, at: 1000 });
  });
  it("remembers nothing for the same tab, another file, a non-sheet page, or a tab that is no puzzle's", () => {
    expect(leftAddress(kid, { spreadsheetId: "LIVE", gid: 11 }, 1)).toBeNull();
    expect(leftAddress(kid, { spreadsheetId: "OTHER", gid: 12 }, 1)).toBeNull();
    expect(leftAddress(kid, null, 1)).toBeNull();
    expect(leftAddress(undefined, { spreadsheetId: "LIVE", gid: 12 }, 1)).toBeNull();
    for (const flag of [{ page: true }, { drawer: true }, { hunt_sheet: true }]) {
      expect(leftAddress({ ...kid, ...flag }, { spreadsheetId: "LIVE", gid: 12 }, 1)).toBeNull();
    }
  });

  it("lists the registered tabs and the tabs that left inside the window, each once", () => {
    const entries = [[1, kid], [2, { id: 8, spreadsheetId: "LIVE", gid: 12 }], [3, { id: 8, spreadsheetId: "LIVE", gid: 12 }]];
    const left = new Map([
      [1, { spreadsheetId: "LIVE", gid: 99, id: 7, at: 5000 }],   // registered wins
      [2, { spreadsheetId: "LIVE", gid: 11, id: 7, at: 5000 }],   // hopped off Kid's tab just now
      [3, { spreadsheetId: "LIVE", gid: 11, id: 7, at: 1000 }],   // left it too long ago
      [4, { spreadsheetId: "LIVE", gid: 13, id: 9, at: 5000 }],   // another puzzle
    ]);
    expect(movedAddresses({ entries, left, puzzleIds: [7], now: 6000, windowMs: 2000 })).toEqual([
      [1, { spreadsheetId: "LIVE", gid: 11 }],
      [2, { spreadsheetId: "LIVE", gid: 11 }],
    ]);
  });
  it("uses a ten second window unless told otherwise", () => {
    const left = new Map([[2, { spreadsheetId: "LIVE", gid: 11, id: 7, at: 0 }]]);
    expect(movedAddresses({ entries: [], left, puzzleIds: [7], now: LEFT_WINDOW_MS })).toHaveLength(1);
    expect(movedAddresses({ entries: [], left, puzzleIds: [7], now: LEFT_WINDOW_MS + 1 })).toEqual([]);
  });

  const res = { moved: true, moved_to: "https://docs.google.com/spreadsheets/d/SOLVED/edit#gid=500" };
  const asked = { spreadsheetId: "LIVE", gid: 11 };
  it("sends on a tab that Sheets has already hopped to a neighbour", () => {
    expect(movedTargetAfterHop({ res, asked, currentUrl: SHEET(12) })).toBe(res.moved_to);
    expect(movedTargetAfterHop({ res, asked, currentUrl: SHEET(11) })).toBe(res.moved_to);
  });
  it("leaves a tab that has gone to another file, is already there, or was not moved", () => {
    expect(movedTargetAfterHop({ res, asked, currentUrl: "https://docs.google.com/spreadsheets/d/OTHER/edit#gid=12" })).toBeNull();
    expect(movedTargetAfterHop({ res, asked, currentUrl: "https://example.com/" })).toBeNull();
    const back = { moved: true, moved_to: SHEET(12) };
    expect(movedTargetAfterHop({ res: back, asked, currentUrl: SHEET(12) })).toBeNull();
    expect(movedTargetAfterHop({ res: { puzzle: {} }, asked, currentUrl: SHEET(12) })).toBeNull();
  });
});
