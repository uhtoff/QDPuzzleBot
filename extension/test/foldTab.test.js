import { describe, it, expect } from "vitest";
import { foldDuplicate } from "../src/lib/foldTab.js";

// A fake browser whose registry entry for the target is dropped as soon as the target
// navigates (as invalidateOnNavigate does), recording every call in order.
function fakeApi({ open = true } = {}) {
  const calls = [];
  let registered = open;
  return {
    calls,
    api: {
      focus: (id) => void calls.push(["focus", id]),
      stillTarget: (id) => (calls.push(["check", id]), registered),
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
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, switchTo: "U#gid=5", api })).toBe(true);
    expect(calls).toEqual([["focus", 1], ["check", 1], ["remove", 2], ["update", 1, "U#gid=5"]]);
  });
  it("without a switch only focuses and closes", async () => {
    const { api, calls } = fakeApi();
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, switchTo: null, api })).toBe(true);
    expect(calls).toEqual([["focus", 1], ["check", 1], ["remove", 2]]);
  });
  it("keeps the duplicate, and leaves the target alone, when the target is gone", async () => {
    const { api, calls } = fakeApi({ open: false });
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, switchTo: "U#gid=5", api })).toBe(false);
    expect(calls).toEqual([["focus", 1], ["check", 1]]);
  });
  it("a failing focus or remove does not stop the fold", async () => {
    const calls = [];
    const api = {
      focus: () => Promise.reject(new Error("x")),
      stillTarget: () => true,
      remove: () => Promise.reject(new Error("y")),
      update: (id, p) => void calls.push(["update", id, p.url]),
    };
    expect(await foldDuplicate({ newTabId: 2, targetId: 1, switchTo: "U", api })).toBe(true);
    expect(calls).toEqual([["update", 1, "U"]]);
  });
});
