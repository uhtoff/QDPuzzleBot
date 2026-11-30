import { describe, expect, it } from "vitest";
import { dropRequestOnActivate, needsConfirmFor, filterPuzzles, needsConfirm, pageMatchPath, pickerView } from "../src/lib/linkPicker.js";

describe("pageMatchPath", () => {
  it("pathEncodesAndOmitsEmpty", () => {
    const p = pageMatchPath({ url: "https://x.org/a?b=1&c=2", title: "A & B", huntUid: "", hintUid: null });
    expect(p).toBe("/api/page-match?url=https%3A%2F%2Fx.org%2Fa%3Fb%3D1%26c%3D2&title=A+%26+B");
    expect(pageMatchPath({ url: "https://x.org", title: "", huntUid: "h1", hintUid: "h2" })).toBe(
      "/api/page-match?url=https%3A%2F%2Fx.org&hunt_uid=h1&hint_uid=h2",
    );
  });
});

describe("filterPuzzles", () => {
  it("filterAccentInsensitiveKeepsOrder", () => {
    const ps = [{ name: "Zebra Café" }, { name: "Other" }, { name: "cafe au lait" }];
    expect(filterPuzzles(ps, "CAFÉ").map((p) => p.name)).toEqual(["Zebra Café", "cafe au lait"]);
    expect(filterPuzzles(ps, "  ")).toEqual(ps);
  });
});

describe("needsConfirm", () => {
  it("confirmOnlyForHandSet", () => {
    expect(needsConfirm({ url_is_guess: false })).toBe(true);
    expect(needsConfirm({ url_is_guess: true })).toBe(false);
  });
});

describe("pickerView", () => {
  it("badUrlShowsNotice", () => {
    expect(pickerView({ error: "bad_url" }).mode).toBe("notice");
  });
  it("nullHuntChoosesHunt", () => {
    const v = pickerView({ hunt: null, candidates: [{ uid: "a", name: "A" }], puzzles: [] });
    expect(v).toEqual({ mode: "choose_hunt", candidates: [{ uid: "a", name: "A" }] });
  });
  it("listWhenHunt", () => {
    const v = pickerView({ hunt: { uid: "a", name: "A" }, candidates: [], puzzles: [{ id: 1 }] });
    expect(v.mode).toBe("list");
    expect(v.puzzles).toEqual([{ id: 1 }]);
  });
});

describe("request lifetime and confirm skip", () => {
  it("drops only for another tab", () => {
    expect(dropRequestOnActivate({ tabId: 1 }, 2)).toBe(true);
    expect(dropRequestOnActivate({ tabId: 1 }, 1)).toBe(false);
    expect(dropRequestOnActivate(null, 1)).toBe(false);
  });
  it("skips confirm for same url ignoring trailing slash", () => {
    expect(needsConfirmFor({ url_is_guess: false, url: "https://x.org/a/" }, "https://x.org/a")).toBe(false);
    expect(needsConfirmFor({ url_is_guess: false, url: "https://x.org/a" }, "https://x.org/b")).toBe(true);
    expect(needsConfirmFor({ url_is_guess: true, url: "https://x.org/a" }, "https://x.org/b")).toBe(false);
  });
});
