import { describe, it, expect } from "vitest";
import { foldDuplicate } from "../src/lib/foldTab.js";

// A fake browser whose registry entry for the target is dropped as soon as the target
// navigates (as invalidateOnNavigate does), recording every call in order.
// `targetSheet` is the spreadsheet the target is registered as; `newSheet` the one the
// new tab is on now.
function fakeApi({ open = true, targetSheet = "S1", newSheet = "S1" } = {}) {
  const calls = [];
  let registered = open;
  return {
    calls,
    api: {
      focus: (id) => void calls.push(["focus", id]),
      stillTarget: (id, spreadsheetId) => (calls.push(["check", id, spreadsheetId]), registered && targetSheet === spreadsheetId),
      currentSheet: (id) => (calls.push(["reread", id]), newSheet),
      remove: (id) => void calls.push(["remove", id]),
      update: (id, props) => {
        calls.push(["update", id, props.url]);
        registered = false; // navigating drops the entry until the re-lookup lands
      },
    },
  };
}

describe("foldDuplicate", () => {
  it("closes the duplicate, then switches the kept tab to the link's sheet tab", async () => {
    const { api, calls } = fakeApi();
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: "U#gid=5", api })).toBe(true);
    expect(calls).toEqual([["focus", 1], ["check", 1, "S1"], ["reread", 2], ["remove", 2], ["update", 1, "U#gid=5"]]);
  });
  it("without a switch only focuses and closes", async () => {
    const { api, calls } = fakeApi();
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: null, api })).toBe(true);
    expect(calls).toEqual([["focus", 1], ["check", 1, "S1"], ["reread", 2], ["remove", 2]]);
  });
  it("keeps the duplicate, and leaves the target alone, when the target is gone", async () => {
    const { api, calls } = fakeApi({ open: false });
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: "U#gid=5", api })).toBe(false);
    expect(calls).toEqual([["focus", 1], ["check", 1, "S1"]]);
  });
  it("checks both tabs against the sheet being folded", async () => {
    const { api, calls } = fakeApi({ targetSheet: "S9", newSheet: "S9" });
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S9", switchTo: null, api })).toBe(true);
    expect(calls).toEqual([["focus", 1], ["check", 1, "S9"], ["reread", 2], ["remove", 2]]);
  });
  it("keeps both tabs as they are when the target now holds another sheet", async () => {
    const { api, calls } = fakeApi({ targetSheet: "S2" });
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: "U#gid=5", api })).toBe(false);
    expect(calls.some(([c]) => c === "remove" || c === "update")).toBe(false);
  });
  it("keeps the new tab when the user has navigated it elsewhere", async () => {
    for (const newSheet of ["S2", null]) {
      const { api, calls } = fakeApi({ newSheet });
      expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: "U#gid=5", api })).toBe(false);
      expect(calls.some(([c]) => c === "remove" || c === "update")).toBe(false);
    }
  });
  it("keeps the new tab when it can no longer be read (closed)", async () => {
    const { api, calls } = fakeApi();
    api.currentSheet = () => Promise.reject(new Error("No tab with id"));
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: null, api })).toBe(false);
    expect(calls.some(([c]) => c === "remove")).toBe(false);
  });
  it("a failing focus or remove does not stop the fold", async () => {
    const calls = [];
    const api = {
      focus: () => Promise.reject(new Error("x")),
      stillTarget: () => true,
      currentSheet: () => "S1",
      remove: () => Promise.reject(new Error("y")),
      update: (id, p) => void calls.push(["update", id, p.url]),
    };
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, spreadsheetId: "S1", switchTo: "U", api })).toBe(true);
    expect(calls).toEqual([["update", 1, "U"]]);
  });
});
