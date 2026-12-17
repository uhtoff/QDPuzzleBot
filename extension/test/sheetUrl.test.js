import { describe, it, expect } from "vitest";
import { gidSwitchUrl, parseSheetUrl, sheetKeyOf } from "../src/lib/sheetUrl.js";

describe("parseSheetUrl", () => {
  it("parses a files-mode URL without gid", () => {
    expect(parseSheetUrl("https://docs.google.com/spreadsheets/d/abc_123-X/edit")).toEqual({ spreadsheetId: "abc_123-X", gid: null });
  });
  it("reads gid from the hash", () => {
    expect(parseSheetUrl("https://docs.google.com/spreadsheets/d/abc/edit#gid=123")).toEqual({ spreadsheetId: "abc", gid: 123 });
  });
  it("reads gid from the query", () => {
    expect(parseSheetUrl("https://docs.google.com/spreadsheets/d/abc/edit?gid=45")).toEqual({ spreadsheetId: "abc", gid: 45 });
  });
  it("hash gid takes precedence over query gid", () => {
    expect(parseSheetUrl("https://docs.google.com/spreadsheets/d/abc/edit?gid=1#gid=2").gid).toBe(2);
  });
  it("gid 0 is a number, not null", () => {
    expect(parseSheetUrl("https://docs.google.com/spreadsheets/d/abc/edit#gid=0").gid).toBe(0);
  });
  it("parses a Solved spreadsheet URL with extra params", () => {
    expect(parseSheetUrl("https://docs.google.com/spreadsheets/d/solvedId/edit?usp=sharing&gid=9#gid=7")).toEqual({ spreadsheetId: "solvedId", gid: 7 });
  });
  it("returns null for non-Sheets URLs", () => {
    expect(parseSheetUrl("https://example.com/spreadsheets/d/abc/edit")).toBeNull();
    expect(parseSheetUrl("https://docs.google.com/document/d/abc/edit")).toBeNull();
    expect(parseSheetUrl("http://docs.google.com/spreadsheets/d/abc/edit")).toBeNull();
  });
  it("returns null for garbage without throwing", () => {
    expect(parseSheetUrl("not a url")).toBeNull();
    expect(parseSheetUrl("")).toBeNull();
    expect(parseSheetUrl(undefined)).toBeNull();
  });
});

describe("gidSwitchUrl", () => {
  const base = "https://docs.google.com/spreadsheets/d/S/edit";
  it("returns the new URL when it names another sheet tab", () => {
    expect(gidSwitchUrl(base + "#gid=22", 11)).toBe(base + "#gid=22");
    expect(gidSwitchUrl(base + "?gid=22#gid=22", null)).toBe(base + "?gid=22#gid=22");
  });
  it("is null for the same tab, no gid, or not a sheet", () => {
    expect(gidSwitchUrl(base + "#gid=22", 22)).toBeNull();
    expect(gidSwitchUrl(base, 11)).toBeNull();
    expect(gidSwitchUrl("https://example.com/#gid=3", 1)).toBeNull();
    expect(gidSwitchUrl(undefined, 1)).toBeNull();
  });
});

describe("sheetKeyOf", () => {
  it("sheetKeyOf keys a sheet URL by spreadsheet and gid", () => {
    expect(sheetKeyOf("https://docs.google.com/spreadsheets/d/AAA/edit?gid=7#gid=7")).toBe("AAA#7");
    expect(sheetKeyOf("https://docs.google.com/spreadsheets/d/AAA/edit")).toBeNull();
    expect(sheetKeyOf("https://example.com/")).toBeNull();
  });
});
