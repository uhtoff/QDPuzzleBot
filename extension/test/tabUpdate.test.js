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

describe("createTabUpdateHandler (a finished hidden page ends the candidacy at once, R2 + D2)", () => {
  // Firefox (no `tabs` permission) opens a new tab on about:blank and reports that load with a
  // status but no url, before the real page. Only a hidden "complete" forfeits (D2), so this folds.
  it("folds Firefox's new tab onto an open sheet: hidden about:blank loading, then the sheet", async () => {
    const EDIT = "https://docs.google.com/spreadsheets/d/S1/edit";
    const GID = "https://docs.google.com/spreadsheets/d/S1/edit?gid=721855754#gid=721855754";
    const h = harness({ lookupOk: (tab) => !!tab.url });
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 }); // about:blank, hidden
    await h.handler(2, { title: "docs.google.com/spreadsheets/d/S1/edit" }, { id: 2, url: EDIT });
    await h.handler(2, { status: "loading", url: EDIT }, { id: 2, url: EDIT });
    await h.handler(2, { title: "1.5 Review Reference - Google Sheets" }, { id: 2, url: EDIT });
    await h.handler(2, { status: "loading", url: GID }, { id: 2, url: GID });
    await h.handler(2, { status: "loading", url: GID }, { id: 2, url: GID });
    await h.handler(2, { favIconUrl: "https://ssl.gstatic.com/x.ico" }, { id: 2, url: GID });
    await h.handler(2, { status: "complete" }, { id: 2, url: GID });
    expect(h.queued.reuse).toEqual([2]);
    expect(h.queued.sheets).toEqual([[2, "S1"]]);
  });

  it("never queues a fold for a new tab that reported a page with no readable address first", async () => {
    const h = harness({ lookupOk: (tab) => !!tab.url });
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 }); // Chrome hides an ungranted host's address
    await h.handler(2, { status: "complete" }, { id: 2 });
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // no time passes
    expect(h.queued.reuse).toEqual([]);
    expect(h.queued.board).toEqual([]);
  });

  it("a Sheets cell link through an unreadable redirect that completes is not folded (accepted cost of R2)", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 }); // google.com/url hop
    await h.handler(2, { status: "complete" }, { id: 2 }); // D2: the finished unreadable page forfeits
    h.tick(500);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([]);
    expect(h.queued.board).toEqual([]);
  });

  it("a page that loads hidden for 2 s, completes, and 3 s later reaches an open sheet is not folded", async () => {
    const h = harness({ lookupOk: (tab) => !!tab.url }); // a hidden page registers nothing
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2 });
    h.tick(2000);
    await h.handler(2, { status: "complete" }, { id: 2 });
    h.tick(3000); // the user reads the page, then navigates
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([]);
    expect(h.queued.board).toEqual([]);
  });

  it("a status event whose tab still carries a readable address keeps the candidacy", async () => {
    const h = harness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "loading" }, { id: 2, url: SHEET });
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    expect(h.queued.reuse).toEqual([2]);
  });

  it("a hidden page after the first page ends a candidacy that is still waiting for its lookup", async () => {
    let ok = false;
    const h = harness({ lookupOk: () => ok });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET }); // lookup fails
    await h.handler(2, { status: "loading" }, { id: 2 }); // the user goes to a hidden page...
    await h.handler(2, { status: "complete" }, { id: 2 }); // ...which finishes loading (D2)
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

describe("createTabUpdateHandler decision log: fold.forfeit only for a tab that could fold", () => {
  const withLog = () => {
    const lines = [];
    const arrivals = createArrivals();
    let t = 1000;
    const handler = createTabUpdateHandler({
      arrivals,
      ready: Promise.resolve(),
      registry: { get: () => undefined },
      refreshTab: async () => {},
      queueBoardReuse: () => {},
      queueReuse: () => {},
      now: () => t,
      log: (kind, data) => lines.push([kind, data]),
    });
    return { lines, arrivals, handler };
  };
  it("a long-open tab finishing an unreadable page logs nothing", async () => {
    const h = withLog();
    await h.handler(9, { status: "complete" }, { id: 9 });
    expect(h.lines).toEqual([]);
  });
  it("a fresh arrival finishing an unreadable page logs one forfeit", async () => {
    const h = withLog();
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "complete" }, { id: 2 });
    expect(h.lines).toEqual([["fold.forfeit", { tabId: 2, reason: "an unreadable page finished loading" }]]);
    await h.handler(2, { status: "complete" }, { id: 2 }); // already forfeited: quiet
    expect(h.lines).toHaveLength(1);
  });
  it("a candidate finishing an unreadable page logs its forfeit", async () => {
    const h = withLog();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: SHEET, status: "loading" }, { id: 2, url: SHEET });
    h.lines.length = 0;
    await h.handler(2, { status: "complete" }, { id: 2 });
    expect(h.lines).toEqual([["fold.forfeit", { tabId: 2, reason: "an unreadable page finished loading" }]]);
  });
});

// Finding 19b: a new tab whose first readable page is a puzzle page (`pageKey`) queues a page fold,
// bound to that page's normalised URL.
describe("createTabUpdateHandler (puzzle-page folding)", () => {
  const PAGE = "https://puzzleboat.com/p1/start";
  function pageHarness({ key = () => PAGE, lookupMs = 0 } = {}) {
    const queued = [];
    let t = 1000;
    const arrivals = createArrivals();
    const handler = createTabUpdateHandler({
      arrivals,
      ready: Promise.resolve(),
      registry: { get: () => undefined },
      // As background.js does: the page resolved, then the handler is told.
      refreshTab: async (tab) => {
        t += lookupMs;
        handler.pageResolved(tab.id);
      },
      queueBoardReuse: () => {},
      queueReuse: () => {},
      pageKey: key,
      queuePageReuse: (id, page) => queued.push([id, page]),
      now: () => t,
    });
    return { queued, arrivals, handler };
  }

  it("queues a fold for a new tab's first page when it is a puzzle page", async () => {
    const h = pageHarness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: PAGE + "/#top", status: "loading" }, { id: 2, url: PAGE + "/#top" });
    await h.handler(2, { status: "complete" }, { id: 2, url: PAGE + "/#top" });
    expect(h.queued).toEqual([[2, PAGE]]);
  });

  it("does not queue when the tab's first page was another page", async () => {
    const h = pageHarness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: "https://puzzleboat.com/about", status: "loading" }, { id: 2, url: "https://puzzleboat.com/about" });
    await h.handler(2, { url: PAGE, status: "loading" }, { id: 2, url: PAGE });
    expect(h.queued).toEqual([]);
  });

  it("does not queue when the page is no puzzle page", async () => {
    const h = pageHarness({ key: () => null });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: PAGE, status: "loading" }, { id: 2, url: PAGE });
    expect(h.queued).toEqual([]);
  });

  it("does not queue once 30 s have passed since the first page", async () => {
    const h = pageHarness({ lookupMs: 31000 });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: PAGE, status: "loading" }, { id: 2, url: PAGE });
    expect(h.queued).toEqual([]);
  });

  it("a tab that moved on from its first page loses its page candidacy, even coming back", async () => {
    let known = false; // the page is not yet known as a puzzle page (e.g. the key table not yet loaded)
    const h = pageHarness({ key: () => (known ? PAGE : null) });
    h.arrivals.created(2, 1000);
    await h.handler(2, { url: PAGE, status: "loading" }, { id: 2, url: PAGE });
    await h.handler(2, { url: "https://puzzleboat.com/about", status: "loading" }, { id: 2, url: "https://puzzleboat.com/about" });
    known = true;
    await h.handler(2, { url: PAGE, status: "loading" }, { id: 2, url: PAGE });
    expect(h.queued).toEqual([]);
  });

  it("a hidden page that finished loading forfeits", async () => {
    const h = pageHarness();
    h.arrivals.created(2, 1000);
    await h.handler(2, { status: "complete" }, { id: 2 });
    await h.handler(2, { url: PAGE, status: "loading" }, { id: 2, url: PAGE });
    expect(h.queued).toEqual([]);
  });
});
