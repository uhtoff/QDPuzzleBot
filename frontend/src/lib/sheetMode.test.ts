import { describe, expect, it } from "vitest";
import { canHaveSolvedSheet, SHEET_MODE_OPTIONS, sheetModeLabel } from "./sheetMode";

describe("the three sheet modes", () => {
  it("offers files, groups and tabs, each with a label and a description", () => {
    expect(SHEET_MODE_OPTIONS.map((o) => o.value)).toEqual(["files", "groups", "tabs"]);
    for (const o of SHEET_MODE_OPTIONS) {
      expect(o.label.length).toBeGreaterThan(0);
      expect(o.description.length).toBeGreaterThan(0);
    }
  });
  it("labels each mode", () => {
    expect(sheetModeLabel("files")).toBe("One spreadsheet per puzzle");
    expect(sheetModeLabel("groups")).toBe("One spreadsheet per group");
    expect(sheetModeLabel("tabs")).toBe("Tabs in one spreadsheet");
  });
  it("allows a solved-puzzles spreadsheet only in a tabs hunt", () => {
    expect(canHaveSolvedSheet("tabs")).toBe(true);
    expect(canHaveSolvedSheet("files")).toBe(false);
    expect(canHaveSolvedSheet("groups")).toBe(false);
  });
});

import { ownSheetUrls, spreadsheetIdOf } from "./sheetMode";

const sheet = (id: string, gid = 0) => `https://docs.google.com/spreadsheets/d/${id}/edit#gid=${gid}`;
const HUNT = { sheet_url: "https://docs.google.com/spreadsheets/d/MAIN", solved_sheet_url: "https://docs.google.com/spreadsheets/d/SOLVED" };

describe("spreadsheetIdOf", () => {
  it("reads the id from a sheet link, with or without a tab", () => {
    expect(spreadsheetIdOf(sheet("ABC_-9", 12))).toBe("ABC_-9");
    expect(spreadsheetIdOf("https://docs.google.com/spreadsheets/d/ABC")).toBe("ABC");
  });
  it("is null for no link or a link that is not a spreadsheet", () => {
    expect(spreadsheetIdOf(null)).toBeNull();
    expect(spreadsheetIdOf("https://example.com/x")).toBeNull();
  });
});

describe("ownSheetUrls (which sheets the group's open-as-tabs button opens)", () => {
  it("is every puzzle's file in a hunt with one spreadsheet per puzzle", () => {
    const puzzles = [{ sheet_url: sheet("A") }, { sheet_url: sheet("B") }, { sheet_url: null }];
    expect(ownSheetUrls(puzzles, HUNT)).toEqual([sheet("A"), sheet("B")]);
  });
  it("is nothing where every puzzle is a tab of the hunt's own spreadsheets", () => {
    const puzzles = [{ sheet_url: sheet("MAIN", 1) }, { sheet_url: sheet("SOLVED", 2) }];
    expect(ownSheetUrls(puzzles, HUNT)).toEqual([]);
  });
  it("decides per puzzle in a hunt that holds both kinds", () => {
    const puzzles = [{ sheet_url: sheet("MAIN", 1) }, { sheet_url: sheet("A") }, { sheet_url: sheet("SOLVED", 2) }];
    expect(ownSheetUrls(puzzles, HUNT)).toEqual([sheet("A")]);
  });
  it("opens a spreadsheet that several puzzles share only once, at the first of them", () => {
    const puzzles = [{ sheet_url: sheet("PLUM", 1) }, { sheet_url: sheet("PLUM", 2) }, { sheet_url: sheet("A") }];
    expect(ownSheetUrls(puzzles, HUNT)).toEqual([sheet("PLUM", 1), sheet("A")]);
  });
  it("works for a hunt with no solved spreadsheet", () => {
    expect(ownSheetUrls([{ sheet_url: sheet("A") }], { sheet_url: HUNT.sheet_url, solved_sheet_url: null })).toEqual([sheet("A")]);
  });
});
