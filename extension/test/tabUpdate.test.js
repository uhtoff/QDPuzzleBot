import { describe, it, expect } from "vitest";
import { createTabUpdateHandler } from "../src/lib/tabUpdate.js";
import { createArrivals } from "../src/lib/boardReuse.js";

const SHEET = "https://docs.google.com/spreadsheets/d/S1/edit#gid=0";
const OTHER_TAB = "https://docs.google.com/spreadsheets/d/S1/edit#gid=7";

// A registry the fake lookup fills: `lookupOk` decides whether the lookup registers the tab.
function harness({ lookupOk = () => true } = {}) {
  const entries = new Map();
  const queued = { reuse: [], board: [], sheets: [] };
  let t = 1000;
  const arrivals = createArrivals();
  const handler = createTabUpdateHandler({
    arrivals,
    ready: Promise.resolve(),
    registry: { get: (id) => entries.get(id) },
    refreshTab: async (tab) => {
      if (lookupOk(tab)) entries.set(tab.id, { spreadsheetId: "S1" });
    },
    queueBoardReuse: (id) => queued.board.push(id),
    queueReuse: (id, spreadsheetId) => {
      queued.reuse.push(id);
      queued.sheets.push([id, spreadsheetId]);
    },
    now: () => t,
  });
  return { entries, queued, arrivals, handler, tick: (ms) => (t += ms) };
}

describe("createTabUpdateHandler (sheet-tab folding only for a new tab's first page)", () => {
  it("queues a fold for a new tab's first page when it is a sheet", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([2]);
  });

  it("does not fold a long-open tab whose earlier lookup failed, when a later lookup succeeds", async () => {
    let ok = false;
    const h = harness({ lookupOk: () => ok });
    // Open for a long time (created before the extension, or long ago): never fresh.
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // lookup fails
    expect(h.entries.has(2)).toBe(false);
    ok = true;
    await h.handler(2, { url: OTHER_TAB }, { id: 2, url: OTHER_TAB }); // user clicks another sheet tab
    expect(h.queued.reuse).toEqual([]);
  });

  it("does not fold a registered-then-dropped tab on its next lookup", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([2]);
    h.entries.delete(2); // e.g. invalidated by a navigation, or a second event racing the first
    await h.handler(2, { status: "complete" }, { id: 2, url: SHEET });
    await h.handler(2, { url: OTHER_TAB }, { id: 2, url: OTHER_TAB });
    expect(h.queued.reuse).toEqual([2]);
  });

  it("claims the first page of a sheet tab, so its later events are not arrivals", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    // The first page was claimed: the board path cannot treat a later URL as the first.
    expect(h.arrivals.arrived(2, OTHER_TAB, 1001)).toBe(false);
  });

  it("does not fold a new tab that reaches the sheet after its 30 s window", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    h.tick(31000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([]);
  });

  it("still offers the first page to the board path", async () => {
    const h = harness({ lookupOk: () => false });
    h.arrivals.created(3, 1000);
    const board = "https://dash.test/hunts/h1";
    await h.handler(3, { url: board, status: "loading" }, { id: 3, url: board });
    expect(h.queued.board).toEqual([3]);
    expect(h.queued.reuse).toEqual([]);
  });
});

describe("createTabUpdateHandler (a hidden page the tab stayed on ends the candidacy, R2)", () => {
  it("never queues a fold for a new tab that stayed over 3 s on a page with no readable address first", async () => {
    const h = harness({ lookupOk: (tab) => !!tab.url });
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 }); // Chrome hides an ungranted host's address
    await h.handler(2, { status: "complete" }, { id: 2 });
    h.tick(3001);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([]);
    expect(h.queued.board).toEqual([]);
  });

  it("a hidden redirect hop that reaches the sheet within 500 ms still folds", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 }); // google.com/url or about:blank hop
    h.tick(500);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([2]);
    expect(h.queued.sheets).toEqual([[2, "S1"]]);
  });

  it("the gap is measured from the last hidden event, at exactly 3 s still a hop", async () => {
    const h = harness({ lookupOk: (tab) => !!tab.url }); // a hidden page registers nothing
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 });
    h.tick(2000);
    await h.handler(2, { status: "complete" }, { id: 2 });
    h.tick(3000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([2]);
  });

  it("a status event whose tab still carries a readable address keeps the candidacy", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2, url: SHEET });
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([2]);
  });

  it("a hidden page stayed on after the first page ends a candidacy that is still waiting for its lookup", async () => {
    let ok = false;
    const h = harness({ lookupOk: () => ok });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // lookup fails
    await h.handler(2, { status: "loading" }, { id: 2 }); // the user goes to a hidden page...
    h.tick(3001);
    ok = true;
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // ...and back
    expect(h.queued.reuse).toEqual([]);
  });

  it("queues the fold with the sheet it was queued for", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.sheets).toEqual([[2, "S1"]]);
  });
});

describe("createTabUpdateHandler (the new tab's candidacy)", () => {
  it("still folds when Sheets' own URL rewrite supersedes the first page's lookup", async () => {
    // The first lookup is superseded (never registers); the rewrite's lookup does.
    const h = harness({ lookupOk: (tab) => tab.url === OTHER_TAB });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    h.tick(800);
    await h.handler(2, { url: OTHER_TAB }, { id: 2, url: OTHER_TAB });
    expect(h.queued.reuse).toEqual([2]);
  });

  it("does not fold a new tab whose first page was another spreadsheet", async () => {
    const OTHER_SS = "https://docs.google.com/spreadsheets/d/S2/edit#gid=0";
    const h = harness({ lookupOk: (tab) => tab.url !== OTHER_SS }); // the first page's lookup is superseded
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: OTHER_SS, status: "loading" }, { id: 2, url: OTHER_SS });
    h.tick(800);
    await h.handler(2, { url: SHEET }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([]);
  });

  it("stops being a candidate 30 s after its first page", async () => {
    let ok = false;
    const h = harness({ lookupOk: () => ok });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // lookup fails
    h.tick(31000);
    ok = true;
    await h.handler(2, { url: OTHER_TAB }, { id: 2, url: OTHER_TAB });
    expect(h.queued.reuse).toEqual([]);
  });

  it("forgets a closed tab", async () => {
    let ok = false;
    const h = harness({ lookupOk: () => ok });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // lookup fails
    h.handler.removed(2);
    ok = true;
    await h.handler(2, { status: "complete" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([]);
  });
});
