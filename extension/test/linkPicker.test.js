import { describe, expect, it } from "vitest";
import { dropRequestOnActivate, needsConfirmFor, filterPuzzles, needsConfirm, pageMatchRequest, huntLabel, linkConflict, pickerView, pickerLoadNotice } from "../src/lib/linkPicker.js";

describe("pageMatchRequest", () => {
  it("pathEncodesAndOmitsEmpty", () => {
    const r = pageMatchRequest({ url: "https://x.org/a?b=1&c=2", title: "A & B", huntUid: "", hintUid: null });
    expect(r).toEqual({ path: "/api/page-match", body: { url: "https://x.org/a?b=1&c=2", title: "A & B" } });
    expect(pageMatchRequest({ url: "https://x.org", title: "", huntUid: "h1", hintUid: "h2" })).toEqual({
      path: "/api/page-match",
      body: { url: "https://x.org", hunt_uid: "h1", hint_uid: "h2" },
    });
    expect(Object.keys(pageMatchRequest({ url: "https://x.org" }).body)).toEqual(["url"]);
  });
});

describe("huntLabel", () => {
  it("appendsTeamOnlyWhenPresent", () => {
    expect(huntLabel({ name: "Hunt", team: "Alpha" })).toBe("Hunt \u2014 Alpha");
    expect(huntLabel({ name: "Hunt", team: null })).toBe("Hunt");
    expect(huntLabel({ name: "Hunt", team: "" })).toBe("Hunt");
  });
});

describe("linkConflict", () => {
  it("onlyForUrlChanged409", () => {
    expect(linkConflict({ status: 409, error: "url_changed", current_url: "https://x/" })).toEqual({ currentUrl: "https://x/" });
    expect(linkConflict({ status: 409, error: "other", current_url: "https://x/" })).toBeNull();
    expect(linkConflict({ status: 404, error: "url_changed" })).toBeNull();
    expect(linkConflict(null)).toBeNull();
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

describe("pickerLoadNotice", () => {
  it("noRouteIsUnsupported", () => {
    expect(pickerLoadNotice({ error: "404", status: 404 }, null)).toBe("This dashboard doesn't support linking pages yet.");
  });
  it("postRouteMissingIs405", () => {
    expect(pickerLoadNotice({ error: "405", status: 405 }, null)).toBe("This dashboard doesn't support linking pages yet.");
  });
  it("explicitHuntNotFoundKeepsOldPath", () => {
    expect(pickerLoadNotice({ error: "404", status: 404 }, "h1")).toBeNull();
    expect(pickerLoadNotice({ error: "not_found", status: 404 }, null)).toBeNull();
  });
  it("otherErrorsAreNotThis", () => {
    expect(pickerLoadNotice({ error: "500", status: 500 }, null)).toBeNull();
    expect(pickerLoadNotice({ hunt: null }, null)).toBeNull();
  });
});
