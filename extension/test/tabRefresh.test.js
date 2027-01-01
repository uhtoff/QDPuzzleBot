import { describe, it, expect } from "vitest";
import { invalidateOnNavigate, pageEntryValid } from "../src/lib/tabRefresh.js";
import { createRegistry } from "../src/lib/registry.js";
import { createLookupGen } from "../src/lib/lookupGen.js";

const url = (id, gid = 0) => "https://docs.google.com/spreadsheets/d/" + id + "/edit#gid=" + gid;

function setup() {
  const posted = [];
  const registry = createRegistry();
  const lookupGen = createLookupGen();
  const failures = new Map();
  const failedFor = new Map();
  const port = {};
  const ports = new Map([[port, 7]]);
  const nav = (tab) => invalidateOnNavigate({ tab, registry, failures, failedFor, lookupGen, ports, post: (p, m) => posted.push(m) });
  // mirrors background.lookup's write-back rule
  const land = (tabId, token, sid) => {
    if (!lookupGen.isCurrent(tabId, token)) return false;
    registry.set(tabId, { spreadsheetId: sid, gid: 0, channel_id: "chanA" });
    return true;
  };
  return { posted, registry, lookupGen, failures, failedFor, nav, land };
}

describe("invalidateOnNavigate", () => {
  it("A->B: loading is delivered, A's late response cannot register A", () => {
    const t = setup();
    t.registry.set(1, { spreadsheetId: "A", gid: 0, channel_id: "chanA" });
    const tokenA = t.lookupGen.begin(1); // A's lookup in flight
    t.registry.delete(1); // (A's entry superseded earlier in flight)
    expect(t.nav({ id: 1, windowId: 7, active: true, url: url("B") })).toBe(true);
    expect(t.posted).toHaveLength(1);
    expect(t.posted[0].state).toBe("loading");
    expect(t.posted[0].puzzle).toBeNull();
    expect(t.land(1, tokenA, "A")).toBe(false);
    expect(t.registry.get(1)).toBeUndefined();
  });
  it("drops a puzzle-page entry when the tab arrives at that same sheet", () => {
    const t = setup();
    t.registry.set(1, { spreadsheetId: "A", gid: 0, channel_id: "chanA", page: true });
    expect(t.nav({ id: 1, windowId: 7, active: true, url: url("A") })).toBe(true);
    expect(t.registry.get(1)).toBeUndefined();
  });
  it("drops a registered A entry immediately", () => {
    const t = setup();
    t.registry.set(1, { spreadsheetId: "A", gid: 0, channel_id: "chanA" });
    t.nav({ id: 1, windowId: 7, active: true, url: url("B") });
    expect(t.registry.get(1)).toBeUndefined();
  });
  it("does not deliver to an inactive tab or other window, but still invalidates", () => {
    const t = setup();
    t.registry.set(1, { spreadsheetId: "A", gid: 0 });
    t.nav({ id: 1, windowId: 7, active: false, url: url("B") });
    expect(t.posted).toHaveLength(0);
    expect(t.registry.get(1)).toBeUndefined();
  });
  it("no invalidation or flash for the cached sheet, a non-sheet URL, or the same failing URL", () => {
    const t = setup();
    t.registry.set(1, { spreadsheetId: "A", gid: 0 });
    expect(t.nav({ id: 1, windowId: 7, active: true, url: url("A") })).toBe(false);
    expect(t.nav({ id: 1, windowId: 7, active: true, url: "https://example.com/" })).toBe(false);
    t.failedFor.set(2, { spreadsheetId: "F", gid: 0 });
    t.failures.set(2, "notfound");
    expect(t.nav({ id: 2, windowId: 7, active: true, url: url("F") })).toBe(false);
    expect(t.failures.get(2)).toBe("notfound");
    expect(t.posted).toHaveLength(0);
    expect(t.nav({ id: 2, windowId: 7, active: true, url: url("G") })).toBe(true);
    expect(t.failures.has(2)).toBe(false);
  });
});

describe("pageEntryValid", () => {
  const p1 = { spreadsheetId: "P1SS", gid: 0 };
  const p1Page = { spreadsheetId: "P1SS", gid: 0, page: true, channel_id: "21" };
  it("a sheet target matches a page entry for the same sheet, not another sheet or a sheet-tab entry", () => {
    const target = { puzzleId: 1, sheetUrl: url("P1SS") };
    expect(pageEntryValid(p1Page, { target, source: "key" })).toBe(true);
    expect(pageEntryValid({ ...p1Page, spreadsheetId: "P2SS" }, { target, source: "key" })).toBe(false);
    expect(pageEntryValid({ ...p1Page, page: false }, { target, source: "key" })).toBe(false);
  });
  it("a sheetless target matches only the entry keyed to that puzzle", () => {
    expect(pageEntryValid({ keyed: 4, page: true }, { target: { puzzleId: 4, sheetUrl: null }, source: "key" })).toBe(true);
    expect(pageEntryValid({ keyed: 5, page: true }, { target: { puzzleId: 4, sheetUrl: null }, source: "key" })).toBe(false);
  });
  it("a general target matches only the hunt-chat entry of that hunt", () => {
    const huntChat = { id: null, hunt_chat: true, hunt_uid: "h1", channel_id: "9" };
    const target = { huntUid: "h1", general: true };
    expect(pageEntryValid(huntChat, { target, source: "override" })).toBe(true);
    expect(pageEntryValid({ ...huntChat, hunt_uid: "h2" }, { target, source: "override" })).toBe(false);
    expect(pageEntryValid(p1Page, { target, source: "override" })).toBe(false);
    // and a puzzle target never takes the hunt-chat entry
    expect(pageEntryValid(huntChat, { target: { puzzleId: 1, sheetUrl: null }, source: "key" })).toBe(false);
  });
  it("an exact target is checked like a key target", () => {
    const target = { puzzleId: 1, sheetUrl: url("P1SS") };
    expect(pageEntryValid(p1Page, { target, source: "exact" })).toBe(true);
    expect(pageEntryValid({ ...p1Page, spreadsheetId: "P2SS" }, { target, source: "exact" })).toBe(false);
  });
  it("the remembered sheet matches its own page entry; none matches nothing; no entry is never valid", () => {
    expect(pageEntryValid(p1Page, { target: null, source: "remembered", remembered: p1 })).toBe(true);
    expect(pageEntryValid(p1Page, { target: null, source: "remembered", remembered: { spreadsheetId: "P2SS", gid: 0 } })).toBe(false);
    expect(pageEntryValid(p1Page, { target: null, source: "none" })).toBe(false);
    expect(pageEntryValid(undefined, { target: { puzzleId: 1, sheetUrl: url("P1SS") }, source: "key" })).toBe(false);
  });
});

describe("pageEntryValid: groups", () => {
  const entry = { keyedGroup: 10, page: true, channel_id: "c" };
  it("a group's entry answers for that group only", () => {
    expect(pageEntryValid(entry, { target: { huntUid: "h1", groupId: 10 }, source: "group" })).toBe(true);
    expect(pageEntryValid(entry, { target: { huntUid: "h1", groupId: 11 }, source: "group" })).toBe(false);
    expect(pageEntryValid(entry, { target: { huntUid: "h1", puzzleId: 10, sheetUrl: null }, source: "key" })).toBe(false);
    expect(pageEntryValid({ keyed: 10, page: true }, { target: { huntUid: "h1", groupId: 10 }, source: "group" })).toBe(false);
  });
});
