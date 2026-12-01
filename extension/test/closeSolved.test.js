import { describe, it, expect } from "vitest";
import { shouldApplyLookup, shouldCloseTab, planWindowClose, canClose } from "../src/lib/closeSolved.js";

const url = (id) => "https://docs.google.com/spreadsheets/d/" + id + "/edit#gid=0";

describe("shouldApplyLookup", () => {
  it("does not resurrect a tab closed meanwhile", () => {
    expect(shouldApplyLookup(undefined, "A")).toBe(false);
  });
  it("skips when the tab now holds another spreadsheet", () => {
    expect(shouldApplyLookup({ spreadsheetId: "B" }, "A")).toBe(false);
    expect(shouldApplyLookup({ spreadsheetId: "A" }, "A")).toBe(true);
  });
});

describe("shouldCloseTab", () => {
  it("closes only a tab still on the solved spreadsheet", () => {
    expect(shouldCloseTab({ url: url("A") }, "A")).toBe(true);
    expect(shouldCloseTab({ url: url("B") }, "A")).toBe(false);
    expect(shouldCloseTab({ url: "https://example.com/" }, "A")).toBe(false);
    expect(shouldCloseTab(null, "A")).toBe(false);
  });
  it("keeps a tab that is still loading", () => {
    expect(shouldCloseTab({ url: url("A"), status: "loading" }, "A")).toBe(false);
    expect(shouldCloseTab({ url: url("A"), status: "complete" }, "A")).toBe(true);
  });
  it("keeps a tab navigating to a different or non-sheet page, closes if same", () => {
    expect(shouldCloseTab({ url: url("A"), pendingUrl: url("B") }, "A")).toBe(false);
    expect(shouldCloseTab({ url: url("A"), pendingUrl: "https://example.com/" }, "A")).toBe(false);
    expect(shouldCloseTab({ url: url("A"), pendingUrl: url("A") }, "A")).toBe(true);
  });
});

describe("planWindowClose", () => {
  const t = (id, windowId) => ({ id, windowId });
  it("needs a blank tab only when every tab in the window closes", () => {
    expect(planWindowClose([t(1, 7), t(2, 7)], [t(1, 7), t(2, 7)], 7)).toEqual({ closing: [1, 2], needBlank: true });
    expect(planWindowClose([t(1, 7), t(2, 7), t(3, 7)], [t(1, 7), t(2, 7)], 7)).toEqual({ closing: [1, 2], needBlank: false });
  });
  it("ignores a candidate dragged to another window", () => {
    expect(planWindowClose([t(1, 7), t(2, 7)], [t(1, 7), t(2, 9)], 7)).toEqual({ closing: [1], needBlank: false });
  });
  it("closes nothing when no candidates remain", () => {
    expect(planWindowClose([t(1, 7)], [], 7)).toEqual({ closing: [], needBlank: false });
  });
});

describe("canClose", () => {
  const page = { kind: "page", tabId: 5, spreadsheetId: "A" };
  const sheet = { kind: "sheet", tabId: 5, spreadsheetId: "A" };
  it("closes a page tab wherever it is, unless it is loading or gone", () => {
    expect(canClose(page, { id: 5, status: "complete" })).toBe(true);
    // A readable URL that is a sheet or a dashboard board page is not closable; any other readable page is (see below).
    expect(canClose(page, { id: 5, status: "complete", url: url("B") })).toBe(false);
    expect(canClose(page, { id: 5, status: "complete", url: "https://quarantinedecrypters.com/hunts/x" }, (u) => u.includes("/hunts/"))).toBe(false);
    expect(canClose(page, { id: 5, status: "complete", pendingUrl: url("B") })).toBe(false);
    expect(canClose(page, { id: 5, status: "loading" })).toBe(false);
    expect(canClose(page, null)).toBe(false);
  });
  it("closes a page tab on a readable hunt URL, but not a sheet or board", () => {
    const isBoardUrl = (u) => u.startsWith("https://dash.example/hunts/");
    const done = { id: 5, status: "complete" };
    expect(canClose(page, { ...done, url: "https://hunt.example/p/1" }, isBoardUrl)).toBe(true);
    expect(canClose(page, { ...done, url: url("B") }, isBoardUrl)).toBe(false);
    expect(canClose(page, { ...done, url: "https://dash.example/hunts/x" }, isBoardUrl)).toBe(false);
    expect(canClose(page, { ...done, url: "https://hunt.example/p/1", status: "loading" }, isBoardUrl)).toBe(false);
    expect(canClose(page, { ...done, url: "https://hunt.example/p/1", pendingUrl: "https://hunt.example/p/2" }, isBoardUrl)).toBe(false);
  });
  it("checks a sheet tab against its spreadsheet", () => {
    expect(canClose(sheet, { id: 5, url: url("A") })).toBe(true);
    expect(canClose(sheet, { id: 5, url: url("B") })).toBe(false);
    expect(canClose(sheet, { id: 5, status: "complete" })).toBe(false);
  });
});
