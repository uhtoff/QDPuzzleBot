import { describe, it, expect } from "vitest";
import { movedTarget, tabsOfPuzzles } from "../src/lib/movedTab.js";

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
