// Runs the REAL background.js against a fake `chrome` and `fetch`, to replay a browser's
// tab events end to end (tabs.onCreated/onUpdated/onActivated/onRemoved) through the
// lookup, the new-tab gate (tabUpdate.js) and the fold (maybeReuse / foldDuplicate).
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { targetChannel } from "../src/lib/panelState.js";

const ORIGIN = "https://puzzbot.example";
const HUNT_SS = "HUNTSS";
const FILES_SS = "FILESS";
// A tabs hunt's spreadsheet: gid 7 is Plain, gid 8 is Kid, any other gid is the hunt's own sheet.
const TABS_SS = "TABSSS";
const sheet = (ss, gid) => `https://docs.google.com/spreadsheets/d/${ss}/edit#gid=${gid}`;
// Sheets rewrites the URL as it loads (history.replaceState): the gid moves into the query too.
const rewritten = (ss, gid) => `https://docs.google.com/spreadsheets/d/${ss}/edit?gid=${gid}#gid=${gid}`;

function event() {
  const listeners = [];
  return { listeners, addListener: (f) => listeners.push(f), removeListener() {}, hasListener: () => false, fire: (...a) => listeners.forEach((f) => f(...a)) };
}

// Anything background.js touches that the scenario does not care about: event-like for
// `on*`, otherwise a callable that resolves to undefined.
function auto() {
  return new Proxy(function () {}, {
    get: (_t, k) => (k === "then" ? undefined : typeof k === "string" && k.startsWith("on") ? event() : auto()),
    apply: () => Promise.resolve(undefined),
  });
}

function store(initial = {}) {
  const data = { ...initial };
  return {
    data,
    get: async (defaults) => {
      if (defaults && typeof defaults === "object" && !Array.isArray(defaults)) return { ...defaults, ...Object.fromEntries(Object.keys(defaults).filter((k) => k in data).map((k) => [k, data[k]])) };
      return { ...data };
    },
    set: async (o) => void Object.assign(data, o),
    remove: async () => {},
  };
}

// tabs.query url filter: "https://*.<site>/*" matches the site and any subdomain of it; any other
// pattern keeps the prefix rule.
function urlMatches(pattern, url) {
  const p = String(pattern);
  const m = /^(\w+):\/\/\*\.([^/]+)\/\*$/.exec(p);
  if (!m) return url.startsWith(p.replace(/\*$/, ""));
  let u;
  try { u = new URL(url); } catch { return false; }
  return u.protocol === m[1] + ":" && (u.hostname === m[2] || u.hostname.endsWith("." + m[2]));
}

function fakeChrome() {
  const tabs = new Map();
  const log = [];
  let nextId = 100;
  const ev = { onCreated: event(), onUpdated: event(), onActivated: event(), onRemoved: event(), onAttached: event(), onReplaced: event(), onMoved: event() };
  // Chrome withholds a tab's address from an extension without access to its host (no `tabs`
  // permission): `hideAddress(pred)` marks such addresses, which then read as undefined on every
  // tab the extension sees, and onUpdated reports their loads with a status but no url.
  let hidden = () => false;
  const shown = (url) => (url && hidden(url) ? undefined : url);
  const copy = (t) => ({ ...t, url: shown(t.url), ...("pendingUrl" in t ? { pendingUrl: shown(t.pendingUrl) } : {}) });
  const loading = (url) => (shown(url) ? { status: "loading", url } : { status: "loading" });
  const activate = (id) => {
    const t = tabs.get(id);
    if (!t || t.active) return;
    for (const o of tabs.values()) if (o.windowId === t.windowId) o.active = false;
    t.active = true;
    ev.onActivated.fire({ tabId: id, windowId: t.windowId });
  };
  const api = {
    ...ev,
    get: async (id) => {
      const t = tabs.get(id);
      if (!t) throw new Error("No tab with id: " + id);
      return copy(t);
    },
    query: async (q = {}) =>
      [...tabs.values()]
        .filter((t) => (q.windowId === undefined || t.windowId === q.windowId) && (q.active === undefined || t.active === q.active))
        .filter((t) => !q.url || urlMatches(q.url, t.url ?? ""))
        .map(copy),
    update: async (id, props) => {
      const t = tabs.get(id);
      if (!t) throw new Error("No tab with id: " + id);
      log.push(["update", id, props]);
      if (props.active) activate(id);
      if (props.url) {
        t.url = props.url;
        ev.onUpdated.fire(id, loading(props.url), copy(t));
      }
      return copy(t);
    },
    create: async (props = {}) => {
      const id = nextId++;
      const t = { id, windowId: props.windowId ?? 1, index: tabs.size, url: props.url ?? "", active: false, groupId: -1 };
      tabs.set(id, t);
      log.push(["create", id, props]);
      if (props.active) activate(id);
      ev.onCreated.fire(copy(t));
      if (t.url) {
        t.status = "loading";
        ev.onUpdated.fire(id, loading(t.url), copy(t));
        t.status = "complete";
        ev.onUpdated.fire(id, { status: "complete" }, copy(t));
      }
      return copy(t);
    },
    remove: async (id) => {
      if (!tabs.has(id)) throw new Error("No tab with id: " + id);
      log.push(["remove", id]);
      tabs.delete(id);
      ev.onRemoved.fire(id, { windowId: 1, isWindowClosing: false });
    },
    group: async () => -1,
    move: async (id) => copy(tabs.get(id)),
    // The dashboard content script takes a board link without reloading.
    sendMessage: async (_id, msg) => msg?.type === "openBoardLink",
  };
  const chrome = new Proxy(
    {
      tabs: api,
      windows: { update: async () => ({}), getLastFocused: async () => ({ id: 1 }), WINDOW_ID_NONE: -1, onFocusChanged: event(), onRemoved: event() },
      storage: { session: store(), local: store(), sync: store({ dashboardOrigin: ORIGIN }), onChanged: event() },
      runtime: new Proxy({ id: "ext", getURL: (p) => "chrome-extension://ext/" + p, getManifest: () => ({ version: "1.3.1" }) }, { get: (t, k) => (k in t ? t[k] : typeof k === "string" && k.startsWith("on") ? (t[k] = event()) : auto()) }),
      alarms: { get: async () => undefined, create: async () => {}, clear: async () => true, onAlarm: event() },
      action: auto(),
    },
    { get: (t, k) => (k in t ? t[k] : (t[k] = auto())) },
  );
  // Open a tab already registered: as if it was opened earlier (not a new arrival).
  const existing = (url, extra = {}) => {
    const id = nextId++;
    tabs.set(id, { id, windowId: 1, index: tabs.size, url, active: false, groupId: -1, ...extra });
    return id;
  };
  // A link clicked with target=_blank: the event sequence a real Chromium gives (probe of
  // Chromium 1228): created with no URL, then the first page, then Sheets' URL rewrite.
  const clickLink = (url, rewrite) => {
    const id = nextId++;
    const t = { id, windowId: 1, index: tabs.size, url: "", pendingUrl: undefined, active: false, groupId: -1, openerTabId: undefined };
    tabs.set(id, t);
    activate(id);
    ev.onCreated.fire(copy(t));
    t.url = url;
    t.status = "loading";
    ev.onUpdated.fire(id, loading(url), copy(t));
    t.status = "complete";
    ev.onUpdated.fire(id, { status: "complete" }, copy(t));
    if (rewrite) {
      t.url = rewrite;
      t.status = "loading";
      ev.onUpdated.fire(id, loading(rewrite), copy(t));
      t.status = "complete";
      ev.onUpdated.fire(id, { status: "complete" }, copy(t));
    }
    return id;
  };
  // A link opened in a new tab in Firefox without the `tabs` permission (the user's log, 1.5.0):
  // its initial about:blank load is reported with a status but no url, then a title event that
  // already carries the page, the page's load, Sheets' rewrite (twice), a favicon, and complete.
  const firefoxLink = (url, rewrite) => {
    const id = nextId++;
    const t = { id, windowId: 1, index: tabs.size, url: "about:blank", active: false, groupId: -1 };
    tabs.set(id, t);
    activate(id);
    ev.onCreated.fire({ ...copy(t), url: undefined });
    t.status = "loading";
    ev.onUpdated.fire(id, { status: "loading" }, { ...copy(t), url: undefined });
    t.url = url;
    ev.onUpdated.fire(id, { title: url.replace(/^https:\/\//, "") }, copy(t));
    ev.onUpdated.fire(id, loading(url), copy(t));
    ev.onUpdated.fire(id, { title: "Reference - Google Sheets" }, copy(t));
    t.url = rewrite;
    ev.onUpdated.fire(id, loading(rewrite), copy(t));
    ev.onUpdated.fire(id, loading(rewrite), copy(t));
    ev.onUpdated.fire(id, { favIconUrl: "https://ssl.gstatic.com/docs/spreadsheets/favicon.ico" }, copy(t));
    t.status = "complete";
    ev.onUpdated.fire(id, { status: "complete" }, copy(t));
    return id;
  };
  // An already-open tab navigated (typed URL, in-page link): not a new arrival.
  const navigate = (id, url) => {
    const t = tabs.get(id);
    t.url = url;
    ev.onUpdated.fire(id, loading(url), copy(t));
    ev.onUpdated.fire(id, { status: "complete" }, copy(t));
  };
  // Install a working chrome.permissions holding `origins`. Call before start(); tests that do
  // not keep the auto() stub (every contains() is falsy).
  const permit = (origins) => {
    const current = [...origins];
    const onAdded = event();
    const onRemoved = event();
    chrome.permissions = {
      onAdded,
      onRemoved,
      getAll: async () => ({ origins: [...current], permissions: [] }),
      contains: async (q = {}) => (q.origins ?? []).every((o) => current.includes(o)) && !(q.permissions ?? []).length,
      request: async (q = {}) => {
        const added = (q.origins ?? []).filter((o) => !current.includes(o));
        current.push(...added);
        if (added.length) onAdded.fire({ origins: added, permissions: [] });
        return true;
      },
      remove: async (q = {}) => {
        const gone = (q.origins ?? []).filter((o) => current.includes(o));
        for (const o of gone) current.splice(current.indexOf(o), 1);
        if (gone.length) onRemoved.fire({ origins: gone, permissions: [] });
        return gone.length > 0;
      },
    };
  };
  const hideAddress = (pred) => {
    hidden = pred;
  };
  return { chrome, tabs, log, existing, clickLink, firefoxLink, navigate, permit, hideAddress };
}

// The key table /api/page-keys serves (unset: an older dashboard, 404), and how often it was asked.
let keyTableBody = null;
let keyFetches = 0;
// Set to a fn(respond) to hold a /api/page-keys answer: it receives the release callback.
let keyGate = null;
let keyStatus = null; // when set, /api/page-keys answers this status with an error body
// Set to a fn(release, spreadsheet) to hold a by-sheet answer for one of P1SS/P2SS/P3SS.
let sheetGate = null;
// When true, /api/extension/ws-ticket hands out a ticket so the background opens its socket
// (the test stubs a WebSocket global to catch it).
let wsTicket = false;
// When set, /api/hunts/h1/unread lists these channels (a hunt's unread list, which peeks use).
let huntChannels = null;
let huntChannelsH0 = null; // hunt h0's unread list, when a test serves one
const solvedIds = new Set();
// Group id -> the `puzzle` of its /api/groups/<id>/chat answer (absent: 404).
let groupChats = {};
// The group's own general chat, as the server answers it.
const groupChat = (id, name, channel_id, more = {}) => ({ id: null, name: name + " (general)", solved: false, channel_id, sheet_url: null, hunt_uid: "h1", hunt_archived: false, group_id: id, group_chat: true, ...more });
const BY_SHEET = { P1SS: 1, P2SS: 2, P3SS: 3 };
const TABLE = {
  hunts: [
    {
      uid: "h1",
      name: "Hunt One",
      team: null,
      sites: ["puzzleboat.com"],
      puzzles: [
        { id: 1, name: "P1", keys: ["rmplv"], url: "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV", url_is_guess: false, sheet_url: sheet("P1SS", 0), solved: false },
        { id: 2, name: "P2", keys: ["qwert"], url: "https://puzzleboat.com/index.php?f=showPuzzle&id=QWERT", url_is_guess: false, sheet_url: sheet("P2SS", 0), solved: false },
        { id: 3, name: "P3", keys: [], url: "", url_is_guess: false, sheet_url: sheet("P3SS", 0), solved: false },
      ],
      groups: [{ id: 10, name: "G10", target_puzzle_id: 3, keys: ["younglink"] }],
    },
  ],
};

// `table` with puzzle 1 named "Bad Leads" and a second key "leads", a word of its name: a page keyed
// only by "leads" is not an id key match (finding 16), so Close solved keeps it off the stored link.
const named = (table) => ({ hunts: table.hunts.map((h) => ({ ...h, puzzles: h.puzzles.map((p) => (p.id === 1 ? { ...p, name: "Bad Leads", keys: ["rmplv", "leads"] } : p)) })) });

// A fake panel port: connects, asks for its window's state, and returns every message posted to it.
function connectPanel(windowId = 1) {
  const sent = [];
  const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
  fake.chrome.runtime.onConnect.fire(port);
  port.onMessage.fire({ type: "get", windowId });
  return sent;
}
const lastPuzzle = (sent) => [...sent].reverse().find((m) => m.type === "puzzle");

// The dashboard's by-sheet answers: the hunt's own spreadsheet is a `hunt_sheet` (the hunt's
// general chat, no id or sheet_mode) on any gid; FILES_SS is a files-mode puzzle; TABS_SS is a tabs
// hunt's spreadsheet (gid 7 Plain, gid 8 Kid, any other gid its own sheet).
function fakeFetch() {
  return vi.fn(async (url) => {
    const u = new URL(url);
    const json = (status, body) => ({ ok: status < 400, status, json: async () => body });
    if (u.pathname === "/api/page-keys") {
      keyFetches++;
      const body = keyTableBody;
      const answer = keyStatus ? json(keyStatus, { error: "x" }) : body ? json(200, body) : json(404, { error: "not_found" });
      if (keyGate) {
        const gate = keyGate;
        return new Promise((resolve) => gate(() => resolve(answer)));
      }
      return answer;
    }
    if (u.pathname === "/api/extension/ws-ticket" && wsTicket) return json(200, { ticket: "t" });
    if (u.pathname === "/api/hunts/h1/unread" && huntChannels) return json(200, { channels: huntChannels, hunt_sheet_url: sheet(HUNT_SS, 5) });
    if (u.pathname === "/api/hunts/h0/unread" && huntChannelsH0) return json(200, { channels: huntChannelsH0 });
    // Hunt h1's general chat (a hunt board, or a page set to "General").
    if (u.pathname === "/api/hunts/h1/chat") return json(200, { puzzle: { id: null, name: "Hunt (general)", solved: false, channel_id: "9", hunt_uid: "h1", hunt_archived: false, hunt_chat: true }, bridge_enabled: true });
    // Hunt h0 (another team's copy, or an earlier run): its own general chat.
    if (u.pathname === "/api/hunts/h0/chat") return json(200, { puzzle: { id: null, name: "Old hunt (general)", solved: false, channel_id: "8", hunt_uid: "h0", hunt_archived: false, hunt_chat: true }, bridge_enabled: true });
    if (u.pathname === "/api/puzzles/by-sheet" && BY_SHEET[u.searchParams.get("spreadsheet")]) {
      const id = BY_SHEET[u.searchParams.get("spreadsheet")];
      const answer = json(200, { puzzle: { id, name: "P" + id, solved: solvedIds.has(id), channel_id: String(20 + id), hunt_uid: "h1" }, bridge_enabled: true });
      if (sheetGate) {
        const gate = sheetGate;
        return new Promise((resolve) => gate(() => resolve(answer), u.searchParams.get("spreadsheet")));
      }
      return answer;
    }
    const group = /^\/api\/groups\/(\d+)\/chat$/.exec(u.pathname);
    if (group && groupChats[group[1]]) return json(200, { puzzle: groupChats[group[1]], bridge_enabled: true });
    const byId = /^\/api\/puzzles\/(\d+)\/chat$/.exec(u.pathname);
    if (byId && Object.values(BY_SHEET).includes(Number(byId[1]))) {
      const id = Number(byId[1]);
      return json(200, { puzzle: { id, name: "P" + id, solved: solvedIds.has(id), channel_id: String(20 + id), hunt_uid: "h1" }, bridge_enabled: true });
    }
    if (u.pathname === "/api/puzzles/by-sheet") {
      const ss = u.searchParams.get("spreadsheet");
      if (ss === HUNT_SS)
        return json(200, { puzzle: { id: null, name: "Hunt (general)", solved: false, channel_id: "9", hunt_uid: "h1", hunt_archived: false, hunt_chat: true, hunt_sheet: true }, bridge_enabled: true });
      if (ss === TABS_SS) {
        const gid = u.searchParams.get("gid");
        const tabsPuzzle = { 7: "Plain", 8: "Kid" }[gid];
        if (tabsPuzzle)
          return json(200, { puzzle: { id: Number(gid), name: tabsPuzzle, solved: solvedIds.has(Number(gid)), channel_id: String(20 + Number(gid)), hunt_uid: "h1", sheet_mode: "tabs" }, bridge_enabled: true });
        return json(200, { puzzle: { id: null, name: "Hunt (general)", solved: false, channel_id: "9", hunt_uid: "h1", hunt_archived: false, hunt_chat: true, hunt_sheet: true }, bridge_enabled: true });
      }
      if (ss === FILES_SS)
        return json(200, { puzzle: { id: 5, name: "P", solved: solvedIds.has(5), channel_id: "10", hunt_uid: "h1", sheet_mode: "files" }, bridge_enabled: true });
      return json(404, { error: "not_found_or_forbidden" });
    }
    return json(404, { error: "not_found" });
  });
}

// Let every queued promise chain (lookups, the reuse chain, the fold) run out.
const settle = async () => {
  for (let i = 0; i < 50; i++) await new Promise((r) => setTimeout(r, 0));
};

let fake;
beforeEach(async () => {
  vi.resetModules();
  fake = fakeChrome();
  vi.stubGlobal("chrome", fake.chrome);
  vi.stubGlobal("fetch", fakeFetch());
  keyTableBody = null;
  keyFetches = 0;
  keyGate = null;
  keyStatus = null;
  sheetGate = null;
  wsTicket = false;
  huntChannels = null;
  huntChannelsH0 = null;
  solvedIds.clear();
  groupChats = {};
});
afterEach(() => vi.unstubAllGlobals());

async function start() {
  await import("../src/background.js");
  await settle(); // `ready`, and the scan of already-open sheet tabs registers them
}

// Regression (1.3.1): the onUpdated handler was built at module load with the registry
// object of that moment, but `ready` replaces `registry` with the rehydrated one, so the
// handler never saw a lookup land and no sheet tab was ever folded.
describe("background: folding a new tab into an open one (real background.js)", () => {
  it("never folds a tab whose first page was not a sheet, even within 30 s", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    await start();
    const t = fake.clickLink(`${ORIGIN}/help`);
    await settle();
    fake.navigate(t, sheet(HUNT_SS, 5));
    await settle();
    expect(fake.tabs.has(t)).toBe(true);
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("folds a second hunt-sheet (Reference) tab into the open one", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/"); // the window has other tabs
    await start();
    const dup = fake.clickLink(sheet(HUNT_SS, 5), rewritten(HUNT_SS, 5));
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.tabs.get(ref).active).toBe(true);
    expect(fake.tabs.get(ref).url).toBe(rewritten(HUNT_SS, 5)); // already on that sheet tab
  });

  it("folds a link to another sheet tab of the hunt spreadsheet, and takes the kept tab there", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    await start();
    const dup = fake.clickLink(sheet(HUNT_SS, 7), rewritten(HUNT_SS, 7));
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(ref).active).toBe(true);
    expect(fake.tabs.get(ref).url).toBe(rewritten(HUNT_SS, 7));
  });

  it("folds a tabs-hunt link onto a tab already showing that sheet", async () => {
    const kept = fake.existing(rewritten(TABS_SS, 7));
    fake.existing("https://example.com/");
    await start();
    const dup = fake.clickLink(sheet(TABS_SS, 7), rewritten(TABS_SS, 7));
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(kept).active).toBe(true);
    expect(fake.tabs.get(kept).url).toBe(rewritten(TABS_SS, 7));
  });

  it("opens a tabs-hunt link to another sheet as a new tab", async () => {
    const other = fake.existing(rewritten(TABS_SS, 8));
    fake.existing("https://example.com/");
    await start();
    const dup = fake.clickLink(sheet(TABS_SS, 7), rewritten(TABS_SS, 7));
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.get(other).url).toBe(rewritten(TABS_SS, 8));
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("kept tab moved to another sheet in Sheets: a link to its old sheet is not folded", async () => {
    const t1 = fake.existing(rewritten(TABS_SS, 7), { windowId: 2, active: true });
    fake.existing("https://example.org/", { windowId: 2 });
    fake.existing("https://example.com/");
    await start();
    const origUpdate = fake.chrome.tabs.update;
    let moved = false;
    fake.chrome.tabs.update = async (id, props) => {
      if (id === t1 && props.active && !moved) {
        moved = true; // the solver clicked Kid in Sheets; the registry has not heard yet
        fake.tabs.get(t1).url = rewritten(TABS_SS, 8);
      }
      return origUpdate(id, props);
    };
    const dup = fake.clickLink(sheet(TABS_SS, 7), rewritten(TABS_SS, 7));
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.get(t1).url).toBe(rewritten(TABS_SS, 8));
  });

  it("a REFERENCE link in a tabs hunt never folds into a puzzle tab", async () => {
    const puzzle = fake.existing(rewritten(TABS_SS, 7));
    fake.existing("https://example.com/");
    await start();
    const ref = fake.clickLink(sheet(TABS_SS, 5), rewritten(TABS_SS, 5));
    await settle();
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.tabs.get(puzzle).url).toBe(rewritten(TABS_SS, 7));
  });

  it("folds a files-mode puzzle's sheet opened twice", async () => {
    const kept = fake.existing(rewritten(FILES_SS, 0));
    fake.existing("https://example.com/");
    await start();
    const dup = fake.clickLink(sheet(FILES_SS, 0), rewritten(FILES_SS, 0));
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(kept).active).toBe(true);
  });

  it("hands a second hunt-board tab to the open board", async () => {
    const board = fake.existing(`${ORIGIN}/hunts/h1`);
    fake.existing("https://example.com/");
    await start();
    const dup = fake.clickLink(`${ORIGIN}/hunts/h1`);
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(board).active).toBe(true);
  });

  it("never folds a long-open tab navigated to the hunt spreadsheet (not a new tab)", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    const old = fake.existing("https://example.com/");
    await start();
    fake.navigate(old, sheet(HUNT_SS, 5));
    await settle();
    expect(fake.tabs.has(old)).toBe(true);
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("leaves both tabs alone when the kept tab was navigated away mid-fold", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5), { windowId: 2, active: true });
    fake.existing("https://example.org/", { windowId: 2 });
    fake.existing("https://example.com/");
    await start();
    const origUpdate = fake.chrome.tabs.update;
    let moved = false;
    fake.chrome.tabs.update = async (id, props) => {
      if (id === ref && props.active && !moved) {
        moved = true; // the browser reports the new page before onUpdated is processed
        fake.tabs.get(ref).url = "https://elsewhere.example/";
      }
      return origUpdate(id, props);
    };
    const dup = fake.clickLink(sheet(HUNT_SS, 7), rewritten(HUNT_SS, 7));
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.get(ref).url).toBe("https://elsewhere.example/");
  });

  it("leaves both tabs alone when the kept tab has a pending navigation away mid-fold", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5), { windowId: 2, active: true });
    fake.existing("https://example.org/", { windowId: 2 });
    fake.existing("https://example.com/");
    await start();
    const origUpdate = fake.chrome.tabs.update;
    let moved = false;
    fake.chrome.tabs.update = async (id, props) => {
      if (id === ref && props.active && !moved) {
        moved = true; // the browser reports the new page before onUpdated is processed
        fake.tabs.get(ref).pendingUrl = "https://elsewhere.example/";
      }
      return origUpdate(id, props);
    };
    const dup = fake.clickLink(sheet(HUNT_SS, 7), rewritten(HUNT_SS, 7));
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.get(ref).url).toBe(rewritten(HUNT_SS, 5));
  });
});

// R2: without the `tabs` permission, Chrome reports a page on a host the extension cannot read
// with a status but no url. A new tab that did so may have been somewhere else first (the user
// clicked through, typed, went back), so its first READABLE page is not its first page.
describe("background: folding never closes a tab the user navigated", () => {
  it("never folds a new tab that reported a hidden page before reaching an already-open sheet", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    fake.hideAddress((u) => u.startsWith("https://hunt.example/"));
    await start();
    const t = fake.clickLink("https://hunt.example/p/1");
    await settle();
    fake.navigate(t, sheet(HUNT_SS, 5)); // straight on: no time on the hidden page is needed
    await settle();
    expect(fake.tabs.has(t)).toBe(true);
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("a Sheets cell link through an unreadable redirect is not folded (accepted cost of R2)", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    fake.hideAddress((u) => u.startsWith("https://www.google.com/url"));
    await start();
    const t = fake.clickLink("https://www.google.com/url?q=" + encodeURIComponent(sheet(HUNT_SS, 5)));
    await settle();
    fake.navigate(t, sheet(HUNT_SS, 5)); // the redirect lands at once
    await settle();
    expect(fake.tabs.has(t)).toBe(true);
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  // D2: Firefox reports its new tab's about:blank with a status but no url. Only a finished hidden
  // page forfeits, so a sheet link opened in a new tab folds in Firefox too.
  it("folds Firefox's new tab (hidden about:blank load first) into the already-open sheet", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    await start();
    const dup = fake.firefoxLink(`https://docs.google.com/spreadsheets/d/${HUNT_SS}/edit`, rewritten(HUNT_SS, 5));
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(ref).active).toBe(true);
  });

  it("a fold queued for one sheet does not fold the tab once it is on another", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    const kept = fake.existing(rewritten(FILES_SS, 0));
    fake.existing("https://example.com/");
    await start();
    // Hold the reuse chain: the board check queued at the new tab's first page lists every tab first.
    const origQuery = fake.chrome.tabs.query;
    let release;
    const held = new Promise((r) => (release = r));
    let gated = false;
    fake.chrome.tabs.query = async (q = {}) => {
      if (!gated && Object.keys(q).length === 0) {
        gated = true;
        await held;
      }
      return origQuery(q);
    };
    const dup = fake.clickLink(sheet(FILES_SS, 0)); // its fold for FILES_SS queues behind the held check
    await settle();
    expect(gated).toBe(true);
    fake.navigate(dup, sheet(HUNT_SS, 5)); // the user moves on, to a sheet that is also open
    await settle();
    release();
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(fake.tabs.has(ref)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });
});

// Finding 19b: a new tab whose first page is exactly a puzzle page already open in its window folds into it.
describe("background: folding a new tab that duplicates an open puzzle page", () => {
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  const PB1 = "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV"; // P1's stored link (exact)
  const PB2 = "https://puzzleboat.com/index.php?f=showPuzzle&id=QWERT"; // P2's
  const RULES = "https://puzzleboat.com/rmplv/rules.html"; // keyed to P1, not its stored link
  const removed = () => fake.log.filter(([op]) => op === "remove");
  async function begin(url, { permit = SITES } = {}) {
    fake.permit(permit);
    keyTableBody = TABLE;
    const kept = fake.existing(url);
    fake.existing("https://example.com/", { active: true });
    await start();
    return kept;
  }

  it("a new tab opened exactly on an open puzzle page folds into it", async () => {
    const kept = await begin(PB1);
    const dup = fake.clickLink(PB1 + "#top");
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(kept).active).toBe(true);
  });

  it("a new tab on an open page keyed to one puzzle folds too", async () => {
    const kept = await begin(RULES);
    const dup = fake.clickLink(RULES);
    await settle();
    expect(fake.tabs.has(dup)).toBe(false);
    expect(fake.tabs.get(kept).active).toBe(true);
  });

  it("a tab on that page in another window is not folded into", async () => {
    const far = await begin(PB1);
    fake.tabs.get(far).windowId = 2;
    const dup = fake.clickLink(PB1);
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.has(far)).toBe(true);
    expect(removed()).toEqual([]);
  });

  it("a new tab on a different page does not fold", async () => {
    const kept = await begin(PB1);
    const dup = fake.clickLink(PB2);
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(removed()).toEqual([]);
  });

  it("an ungranted site does not fold (its address is unreadable)", async () => {
    fake.hideAddress((u) => u.startsWith("https://puzzleboat.com/"));
    const kept = await begin(PB1, { permit: [ORIGIN + "/*"] });
    const dup = fake.clickLink(PB1);
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(removed()).toEqual([]);
  });

  it("a new tab that first showed another readable page does not fold", async () => {
    const kept = await begin(PB1);
    const t = fake.clickLink("https://puzzleboat.com/about.html");
    await settle();
    fake.navigate(t, PB1);
    await settle();
    expect(fake.tabs.has(t)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(removed()).toEqual([]);
  });

  it("a long-open tab navigated to an open puzzle page does not fold", async () => {
    const kept = await begin(PB1);
    const old = [...fake.tabs.values()].find((x) => x.url === "https://example.com/").id;
    fake.navigate(old, PB1);
    await settle();
    expect(fake.tabs.has(old)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(removed()).toEqual([]);
  });

  it("a tab older than 30 s when it reaches its first page does not fold", async () => {
    vi.useFakeTimers({ toFake: ["Date"] }); // before the import: the handler keeps Date.now's reference
    const kept = await begin(PB1);
    const t = (await fake.chrome.tabs.create({ active: true })).id; // a blank new tab
    vi.setSystemTime(Date.now() + 31000);
    fake.navigate(t, PB1);
    await settle();
    vi.useRealTimers();
    expect(fake.tabs.has(t)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(removed()).toEqual([]);
  });

  it("a queued fold bails once the tab has moved on, even to another open page", async () => {
    const kept = await begin(PB1);
    const other = fake.existing(PB2);
    // Hold the reuse chain: the board check queued at the new tab's first page lists every tab first.
    const origQuery = fake.chrome.tabs.query;
    let release;
    const held = new Promise((r) => (release = r));
    let gated = false;
    fake.chrome.tabs.query = async (q = {}) => {
      if (!gated && Object.keys(q).length === 0) {
        gated = true;
        await held;
      }
      return origQuery(q);
    };
    const dup = fake.clickLink(PB1); // its fold for PB1 queues behind the held check
    await settle();
    expect(gated).toBe(true);
    fake.navigate(dup, PB2); // the user moves on, to a page that is also open
    await settle();
    release();
    await settle();
    expect(fake.tabs.has(dup)).toBe(true);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(fake.tabs.has(other)).toBe(true);
    expect(removed()).toEqual([]);
  });
});

describe("background: relinking a page tab", () => {
  it("relinking a page to a sheetless puzzle stops showing the old chat", async () => {
    const tab = fake.existing("https://hunt.example/p/1");
    fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: FILES_SS, gid: "0" }]];
    await start();
    expect(fake.chrome.storage.session.data.pageTabEntries.map(([id]) => id)).toContain(tab);
    // A panel connects and reports the relink through a fake port.
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage() {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "linked", windowId: 1, tabId: tab, sheetUrl: null });
    await settle();
    expect(fake.chrome.storage.session.data.pageTabEntries.map(([id]) => id)).not.toContain(tab);
  });
});

describe("background: a link request queued before the panel connected", () => {
  const PAGE = "https://hunt.example/p/1";
  // The shortcut is pressed with no panel connected, so the request is queued; the panel then
  // connects and asks for its tab. Returns the link messages the panel was sent.
  async function pressThenConnect(afterPress) {
    const tab = fake.existing(PAGE, { active: true });
    fake.chrome.commands = { onCommand: event() }; // the auto() stub makes a new event per access
    await start();
    const [pressed] = await fake.chrome.tabs.query({ active: true, windowId: 1 });
    fake.chrome.commands.onCommand.fire("link-page", pressed);
    await settle();
    afterPress(tab);
    const sent = [];
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "get", windowId: 1 });
    await settle();
    return sent.filter((m) => m.type === "link");
  }

  it("is handed to the panel when the tab is still on the same page", async () => {
    const links = await pressThenConnect(() => {});
    expect(links).toHaveLength(1);
    expect(links[0].url).toBe(PAGE);
  });

  it("is dropped when the tab moved to another page before the panel connected", async () => {
    const links = await pressThenConnect((tab) => {
      fake.tabs.get(tab).url = "https://hunt.example/p/2";
    });
    expect(links).toEqual([]);
  });

  it("is dropped when the dashboard origin changed before the panel connected", async () => {
    const links = await pressThenConnect(() => {
      fake.chrome.storage.sync.data.dashboardOrigin = "https://other.example";
      fake.chrome.storage.onChanged.fire({ dashboardOrigin: { newValue: "https://other.example" } }, "sync");
    });
    expect(links).toEqual([]);
  });
});

describe("background: page keys", () => {
  it("fetches the key table at start when the dashboard is granted", async () => {
    fake.permit([ORIGIN + "/*"]);
    keyTableBody = TABLE;
    await start();
    const t = fake.chrome.storage.session.data.pageKeyTable;
    expect(t.origin).toBe(ORIGIN);
    expect(t.hunts[0].uid).toBe("h1");
  });

  it("does not fetch without access to the dashboard", async () => {
    keyTableBody = TABLE;
    await start();
    expect(keyFetches).toBe(0);
  });

  it("an older dashboard (404) leaves an empty table and no error", async () => {
    fake.permit([ORIGIN + "/*"]);
    await start();
    expect(keyFetches).toBe(1);
    expect(fake.chrome.storage.session.data.pageKeyTable.hunts).toEqual([]);
  });

  it("a restored table from another dashboard is discarded", async () => {
    fake.permit([ORIGIN + "/*"]);
    fake.chrome.storage.session.data.pageKeyTable = { origin: "https://old.example", hunts: TABLE.hunts };
    keyStatus = 500; // the refetch keeps `previous`, so only the restore guard can empty the table
    await start();
    expect(keyFetches).toBe(1);
    expect(fake.chrome.storage.session.data.pageKeyTable.hunts).toEqual([]);
  });

  it("a restored table from this dashboard is kept when the refetch fails", async () => {
    fake.permit([ORIGIN + "/*"]);
    fake.chrome.storage.session.data.pageKeyTable = { origin: ORIGIN, hunts: TABLE.hunts };
    keyStatus = 500;
    await start();
    expect(fake.chrome.storage.session.data.pageKeyTable.hunts[0].uid).toBe("h1");
  });

  it("drops an answer that arrives after the dashboard origin changed", async () => {
    fake.permit([ORIGIN + "/*"]);
    keyTableBody = TABLE;
    const releases = [];
    keyGate = (release) => releases.push(release);
    await start();
    expect(releases).toHaveLength(1);
    fake.chrome.storage.sync.data.dashboardOrigin = "https://other.example";
    releases[0]();
    await settle();
    expect(fake.chrome.storage.session.data.pageKeyTable).toBeUndefined();
  });
});

describe("background: chat on a granted hunt site", () => {
  const PB = (id) => `https://puzzleboat.com/index.php?f=showPuzzle&id=${id}`;
  // A page keyed to the puzzle but not its stored link (which is an exact match, D1): the key path.
  const PBK = (id) => `${PB(id)}&part=2`;
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  // The tab opens active in window 1 after start; the panel connects and asks for it.
  async function openOn(url, { permit = SITES, remembered = null, table = TABLE } = {}) {
    fake.permit(permit);
    keyTableBody = table;
    let tabId = null;
    if (remembered) {
      tabId = fake.existing(url, { active: true });
      fake.chrome.storage.session.data.pageTabEntries = [[tabId, { spreadsheetId: remembered, gid: "0" }]];
    }
    await start();
    if (!tabId) tabId = (await fake.chrome.tabs.create({ url, active: true })).id;
    await settle();
    const sent = connectPanel();
    await settle();
    return { tabId, sent };
  }
  const showHere = (sent, msg) => {
    // connectPanel's port is the last one connected: reuse it by posting through a new port of the same window.
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "showHere", windowId: 1, ...msg });
  };

  it("shows the key-matched puzzle's chat", async () => {
    const { sent } = await openOn(PBK("RMPLV"));
    const snap = lastPuzzle(sent);
    expect(snap.puzzle.id).toBe(1);
    expect(snap.pageMatch.source).toBe("key");
    expect(snap.pageMatch.huntUid).toBe("h1");
    expect(snap.pageMatch.matched).toEqual({ kind: "puzzle", puzzle_id: 1, key: "rmplv" });
    expect(snap.pageMatch.url).toBe(PBK("RMPLV"));
    expect(snap.grantSite).toBeNull();
  });

  it("a group page shows its target puzzle's chat", async () => {
    const { sent } = await openOn("https://puzzleboat.com/oot/younglink/hint");
    const snap = lastPuzzle(sent);
    expect(snap.puzzle.id).toBe(3);
    expect(snap.pageMatch.source).toBe("key");
    expect(snap.pageMatch.matched).toEqual({ kind: "group", puzzle_id: 3, group_id: 10, key: "younglink" });
  });

  it("in a remembered tab, navigating from A's page to B's shows B", async () => {
    const { tabId, sent } = await openOn(PBK("RMPLV"), { remembered: "P1SS" });
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
    fake.navigate(tabId, PBK("QWERT"));
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(lastPuzzle(sent).pageMatch.source).toBe("key");
  });

  it("an ambiguous page falls back to the remembered puzzle", async () => {
    const { sent } = await openOn(PB("RMPLV") + "&next=QWERT", { remembered: "P2SS" });
    const snap = lastPuzzle(sent);
    expect(snap.puzzle.id).toBe(2);
    expect(snap.pageMatch.source).toBe("remembered");
    expect(snap.pageMatch.offerPicker).toBe(false);
  });

  it("an ambiguous page with no remembered tab offers the picker", async () => {
    const { sent } = await openOn(PB("RMPLV") + "&next=QWERT");
    const snap = lastPuzzle(sent);
    expect(snap.puzzle).toBeNull();
    expect(snap.state).toBe("not_puzzle");
    expect(snap.pageMatch.source).toBe("none");
    expect(snap.pageMatch.offerPicker).toBe(true);
  });

  it("an override for one URL does not leak to another URL in the same tab", async () => {
    const { tabId, sent } = await openOn(PBK("RMPLV"));
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
    showHere(sent, { tabId, url: PBK("RMPLV"), target: { huntUid: "h1", puzzleId: 3, sheetUrl: sheet("P3SS", 0) } });
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(3);
    expect(lastPuzzle(sent).pageMatch.source).toBe("override");
    fake.navigate(tabId, PBK("QWERT"));
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(lastPuzzle(sent).pageMatch.source).toBe("key");
    fake.navigate(tabId, PBK("RMPLV") + "#top");
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(3);
    expect(lastPuzzle(sent).pageMatch.source).toBe("override");
    fake.navigate(tabId, PB("ZXCVB"));
    await settle();
    expect(lastPuzzle(sent).puzzle).toBeNull();
    expect(lastPuzzle(sent).pageMatch.source).toBe("none");
  });

  it("ignores a showHere for a page the tab has already left", async () => {
    const { tabId, sent } = await openOn(PB("RMPLV"));
    fake.tabs.get(tabId).url = PB("QWERT"); // moved on before the click arrived
    showHere(sent, { tabId, url: PB("RMPLV"), target: { huntUid: "h1", puzzleId: 3, sheetUrl: sheet("P3SS", 0) } });
    await settle();
    expect(fake.chrome.storage.session.data.pageOverrideEntries ?? []).toEqual([]);
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
  });

  it("two puzzles sharing one sheet link (no tab of their own yet): navigating from A's page to B's shows B", async () => {
    const shared = structuredClone(TABLE);
    shared.hunts[0].puzzles[1].sheet_url = shared.hunts[0].puzzles[0].sheet_url;
    const { tabId, sent } = await openOn(PBK("RMPLV"), { table: shared });
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
    fake.navigate(tabId, PBK("QWERT"));
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(lastPuzzle(sent).pageMatch.source).toBe("key");
    fake.navigate(tabId, PBK("RMPLV"));
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
  });

  it("a puzzle with no sheet is shown by its id", async () => {
    const noSheet = structuredClone(TABLE);
    noSheet.hunts[0].puzzles[1].sheet_url = null;
    const { sent } = await openOn(PBK("QWERT"), { table: noSheet });
    const snap = lastPuzzle(sent);
    expect(snap.puzzle.id).toBe(2);
    expect(snap.pageMatch.source).toBe("key");
  });

  it("overrides are dropped when the tab closes", async () => {
    const { tabId, sent } = await openOn(PBK("RMPLV"));
    showHere(sent, { tabId, url: PBK("RMPLV"), target: { huntUid: "h1", puzzleId: 3, sheetUrl: sheet("P3SS", 0) } });
    await settle();
    expect(fake.chrome.storage.session.data.pageOverrideEntries.map(([id]) => id)).toContain(tabId);
    await fake.chrome.tabs.remove(tabId);
    await settle();
    expect(fake.chrome.storage.session.data.pageOverrideEntries.map(([id]) => id)).not.toContain(tabId);
  });

  it("an ungranted site behaves as 1.4.1", async () => {
    const { sent } = await openOn(PB("RMPLV"), { permit: [ORIGIN + "/*"] });
    expect(lastPuzzle(sent).puzzle).toBeNull();
    expect(lastPuzzle(sent).pageMatch).toBeNull();
  });

  it("an ungranted site in a remembered tab shows the remembered puzzle", async () => {
    const { sent } = await openOn(PB("RMPLV"), { permit: [ORIGIN + "/*"], remembered: "P2SS" });
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(lastPuzzle(sent).pageMatch).toBeNull();
  });

  it("a lookup superseded by a navigation does not overwrite the newer page's answer", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    await start();
    const held = [];
    sheetGate = (release, ss) => held.push({ ss, release });
    const tabId = (await fake.chrome.tabs.create({ url: PB("RMPLV"), active: true })).id;
    await settle();
    const sent = connectPanel();
    await settle();
    fake.navigate(tabId, PB("QWERT"));
    await settle();
    expect(held.some((h) => h.ss === "P1SS")).toBe(true);
    expect(held.some((h) => h.ss === "P2SS")).toBe(true);
    for (const h of held.filter((x) => x.ss === "P2SS")) h.release();
    await settle();
    for (const h of held.filter((x) => x.ss === "P1SS")) h.release(); // the stale answers land last
    await settle();
    const snap = lastPuzzle(sent);
    expect(snap.puzzle.id).toBe(2);
    expect(snap.pageMatch.url).toBe(PB("QWERT"));
    expect(snap.pageMatch.matched.puzzle_id).toBe(2);
  });

  // The panel's composer posts to targetChannel(state, puzzle) of the last snapshot it was sent.
  const composerTarget = (sent) => {
    const snap = lastPuzzle(sent);
    return targetChannel(snap.state, snap.puzzle);
  };

  it("navigating from A's page to B's blanks the composer before B's lookup returns", async () => {
    const { tabId, sent } = await openOn(PB("RMPLV"));
    expect(composerTarget(sent)).toBe("21");
    const held = [];
    sheetGate = (release, ss) => held.push({ ss, release });
    fake.navigate(tabId, PB("QWERT"));
    await settle();
    expect(held.some((h) => h.ss === "P2SS")).toBe(true); // B's lookup is still out
    expect(lastPuzzle(sent).state).toBe("loading");
    expect(lastPuzzle(sent).puzzle).toBeNull();
    expect(composerTarget(sent)).toBeNull();
    for (const h of held) h.release();
    await settle();
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(composerTarget(sent)).toBe("22");
  });

  it("navigating from A's page to an unmatched page blanks the composer at once", async () => {
    const { tabId, sent } = await openOn(PB("RMPLV"));
    expect(composerTarget(sent)).toBe("21");
    // Hold the background's tabs.get so the final snapshot cannot land: only an early blank can.
    const realGet = fake.chrome.tabs.get;
    const held = [];
    fake.chrome.tabs.get = (id) => new Promise((resolve) => held.push(() => resolve(realGet(id))));
    fake.navigate(tabId, PB("ZXCVB"));
    await settle();
    expect(composerTarget(sent)).toBeNull();
    fake.chrome.tabs.get = realGet;
    for (const r of held) r();
    await settle();
    expect(lastPuzzle(sent).state).toBe("not_puzzle");
    expect(composerTarget(sent)).toBeNull();
  });

  it("a right-clicked link's press carries the link's match, not the page's", async () => {
    fake.chrome.contextMenus = { onClicked: event(), create: () => {}, remove: (_id, cb) => cb?.() };
    const { tabId, sent } = await openOn(PBK("RMPLV"));
    const tab = await fake.chrome.tabs.get(tabId);
    fake.chrome.contextMenus.onClicked.fire({ menuItemId: "link-page", linkUrl: PBK("QWERT") }, tab);
    await settle();
    const link = sent.filter((m) => m.type === "link").at(-1);
    expect(link.linkUrl).toBe(PBK("QWERT"));
    expect(link.granted).toBe(true);
    expect(link.matched).toEqual({ kind: "puzzle", puzzle_id: 2, key: "qwert" });
  });

  // A panel of window 1 that peeks at another chat (hunt h1's channel "30"); returns what it was sent.
  async function peekingPanel() {
    const sent = [];
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "get", windowId: 1 });
    await settle();
    port.onMessage.fire({ type: "peek", windowId: 1, huntUid: "h1", channelId: "30" });
    await settle();
    expect(lastPuzzle(sent).peek).toBeTruthy();
    expect(lastPuzzle(sent).puzzle.channel_id).toBe("30");
    return sent;
  }

  it("a panel peeking at another chat keeps its peek when the tab moves from A's page to B's", async () => {
    huntChannels = [{ channel_id: "30", name: "Other", unread: 0 }];
    const { tabId } = await openOn(PB("RMPLV"));
    const sent = await peekingPanel();
    const before = sent.length;
    fake.navigate(tabId, PB("QWERT"));
    await settle();
    expect(sent.slice(before).filter((m) => m.type === "puzzle")).toEqual([]);
    expect(lastPuzzle(sent).puzzle.channel_id).toBe("30");
  });

  it("a panel peeking at another chat keeps its peek when the tab moves to another sheet", async () => {
    huntChannels = [{ channel_id: "30", name: "Other", unread: 0 }];
    fake.permit([ORIGIN + "/*"]);
    await start();
    const tabId = (await fake.chrome.tabs.create({ url: sheet("P1SS", 0), active: true })).id;
    await settle();
    const sent = await peekingPanel();
    const before = sent.length;
    fake.navigate(tabId, sheet("P2SS", 0));
    await settle();
    expect(sent.slice(before).filter((m) => m.type === "puzzle")).toEqual([]);
    expect(lastPuzzle(sent).puzzle.channel_id).toBe("30");
  });

  it("re-reporting the same page does not flash loading", async () => {
    const { tabId, sent } = await openOn(PB("RMPLV"));
    const before = sent.length;
    fake.navigate(tabId, PB("RMPLV"));
    await settle();
    expect(sent.slice(before).filter((m) => m.type === "puzzle" && m.state === "loading")).toEqual([]);
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
  });

  it("the dashboard's own origin is never treated as a hunt site", async () => {
    const onDashboard = structuredClone(TABLE);
    onDashboard.hunts[0].sites = ["puzzbot.example"];
    const { sent } = await openOn(`${ORIGIN}/help?id=RMPLV`, { permit: [ORIGIN + "/*", "https://*.puzzbot.example/*"], table: onDashboard });
    const snap = lastPuzzle(sent);
    expect(snap.puzzle).toBeNull();
    // A dashboard page that is not a board: its own notice, not "not_puzzle" (whose notice invites a
    // toolbar press that does nothing on the dashboard).
    expect(snap.state).toBe("dashboard");
    expect(snap.pageMatch).toBeNull();
  });

  it("a newly loaded key table refreshes the tab each open panel shows, without a tab switch", async () => {
    const sockets = [];
    vi.stubGlobal("WebSocket", class { constructor(url) { this.url = url; this.readyState = 0; sockets.push(this); } close() {} });
    wsTicket = true;
    const { sent } = await openOn(PBK("RMPLV"));
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
    expect(sockets.length).toBeGreaterThan(0);
    const moved = structuredClone(TABLE);
    moved.hunts[0].puzzles[0].keys = [];
    moved.hunts[0].puzzles[1].keys = ["rmplv"];
    keyTableBody = moved;
    const before = keyFetches;
    // (Re)connected: the background reloads the key table. Every socket: a background module left
    // over from an earlier test may have opened one too (its panels are gone, so it delivers nothing).
    for (const ws of sockets) { ws.readyState = 1; ws.onopen(); }
    await settle();
    expect(keyFetches).toBeGreaterThan(before);
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(lastPuzzle(sent).pageMatch.source).toBe("key");
  });

  it("an unchanged key table does not redo the panel's tab", async () => {
    const sockets = [];
    vi.stubGlobal("WebSocket", class { constructor(url) { this.url = url; this.readyState = 0; sockets.push(this); } close() {} });
    wsTicket = true;
    const { sent } = await openOn(PB("RMPLV"));
    const before = sent.filter((m) => m.type === "puzzle").length;
    for (const ws of sockets) { ws.readyState = 1; ws.onopen(); }
    await settle();
    expect(sent.filter((m) => m.type === "puzzle").length).toBe(before);
  });

  it("an older dashboard (404) means no key matching and no error", async () => {
    const { sent } = await openOn(PB("RMPLV"), { table: null });
    const snap = lastPuzzle(sent);
    expect(snap.state).toBe("not_puzzle");
    expect(snap.puzzle).toBeNull();
    expect(snap.pageMatch).toBeNull();
  });
});

describe("background: asking for a hunt site", () => {
  const PB = (id) => `https://puzzleboat.com/index.php?f=showPuzzle&id=${id}`;
  // A page keyed to the puzzle but not its stored link (which is an exact match, D1): the key path.
  const PBK = (id) => `${PB(id)}&part=2`;
  const SITE = "https://*.puzzleboat.com/*";
  // A second port of window 1 that records into `sent` (connectPanel's port is not returned).
  const postFrom = (sent, msg) => {
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ windowId: 1, ...msg });
  };
  beforeEach(() => {
    fake.permit([ORIGIN + "/*"]);
    keyTableBody = TABLE;
  });

  it("opening a puzzle page on an ungranted hunt site offers the grant", async () => {
    await start();
    const sent = connectPanel();
    await settle();
    fake.chrome.runtime.onMessage.fire(
      { action: "openPage", payload: { sheetUrl: sheet("P1SS", 0), puzzleUrl: PB("RMPLV") } },
      { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } },
    );
    await settle();
    const created = [...fake.tabs.values()].find((t) => t.url === PB("RMPLV"));
    expect(created).toBeTruthy();
    const forTab = () => [...sent].reverse().find((m) => m.type === "puzzle" && m.tabId === created.id);
    expect(forTab().grantSite).toBe("puzzleboat.com");
    expect(forTab().puzzle.id).toBe(1); // still the remembered puzzle, as 1.4.1
    const before = sent.length;
    postFrom(sent, { type: "grantDismiss", site: "puzzleboat.com" });
    await settle();
    const next = sent.slice(before).find((m) => m.type === "puzzle" && m.tabId === created.id);
    expect(next).toBeTruthy();
    expect(next.grantSite).toBeNull();
    expect(fake.chrome.storage.session.data.dismissedSites).toEqual(["puzzleboat.com"]);
  });

  it("opening a puzzle page offers the grant even though Chrome hides the ungranted page's address", async () => {
    fake.hideAddress((u) => u.startsWith("https://puzzleboat.com/"));
    await start();
    const sent = connectPanel();
    await settle();
    fake.chrome.runtime.onMessage.fire(
      { action: "openPage", payload: { sheetUrl: sheet("P1SS", 0), puzzleUrl: PB("RMPLV") } },
      { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } },
    );
    await settle();
    const created = [...fake.tabs.values()].find((t) => t.url === PB("RMPLV"));
    expect(created).toBeTruthy();
    expect((await fake.chrome.tabs.get(created.id)).url).toBeUndefined(); // the model holds
    const forTab = () => [...sent].reverse().find((m) => m.type === "puzzle" && m.tabId === created.id);
    expect(forTab().grantSite).toBe("puzzleboat.com");
    expect(forTab().puzzle.id).toBe(1);
  });

  it("a press on an ungranted hunt site carries the grant offer", async () => {
    fake.existing(PB("RMPLV"), { active: true });
    fake.chrome.commands = { onCommand: event() };
    await start();
    const [pressed] = await fake.chrome.tabs.query({ active: true, windowId: 1 });
    fake.chrome.commands.onCommand.fire("link-page", pressed);
    await settle();
    const sent = connectPanel();
    await settle();
    const links = sent.filter((m) => m.type === "link");
    expect(links).toHaveLength(1);
    expect(links[0].url).toBe(PB("RMPLV"));
    expect(links[0].grantSite).toBe("puzzleboat.com");
    expect(links[0].granted).toBe(false);
    expect(links[0].matched).toBeNull();
  });

  it("a pressed tab's offer is the background's, and a grant made elsewhere withdraws it", async () => {
    const tab = fake.existing(PB("RMPLV"), { active: true });
    fake.chrome.commands = { onCommand: event() };
    await start();
    const sent = connectPanel();
    await settle();
    expect(lastPuzzle(sent).grantSite).toBeNull(); // not opened by openPage, not pressed yet
    const [pressed] = await fake.chrome.tabs.query({ active: true, windowId: 1 });
    fake.chrome.commands.onCommand.fire("link-page", pressed);
    await settle();
    expect(sent.filter((m) => m.type === "link").at(-1).grantSite).toBe("puzzleboat.com");
    postFrom(sent, { type: "get" });
    await settle();
    expect(lastPuzzle(sent).tabId).toBe(tab);
    expect(lastPuzzle(sent).grantSite).toBe("puzzleboat.com");
    await fake.chrome.permissions.request({ origins: [SITE] }); // as from Options or the browser
    await settle();
    expect(lastPuzzle(sent).tabId).toBe(tab);
    expect(lastPuzzle(sent).grantSite).toBeNull();
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
  });

  it("granting refreshes the table and the panel", async () => {
    fake.existing(PBK("RMPLV"), { active: true });
    await start();
    const sent = connectPanel();
    await settle();
    expect(lastPuzzle(sent).puzzle).toBeNull();
    expect(lastPuzzle(sent).grantSite).toBeNull(); // only a remembered page tab offers it; a press does elsewhere
    const fetchesBefore = keyFetches;
    await fake.chrome.permissions.request({ origins: [SITE] });
    await settle();
    expect(keyFetches).toBe(fetchesBefore + 1);
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
    expect(lastPuzzle(sent).pageMatch.source).toBe("key");
  });

  it("a grant revoked mid-session falls back to 1.4.1 behaviour", async () => {
    fake.permit([ORIGIN + "/*", SITE]);
    const plain = fake.existing(PBK("RMPLV"), { active: true });
    const remembered = fake.existing(PBK("RMPLV"));
    fake.chrome.storage.session.data.pageTabEntries = [[remembered, { spreadsheetId: "P2SS", gid: "0" }]];
    await start();
    const sent = connectPanel();
    await settle();
    expect(lastPuzzle(sent).tabId).toBe(plain);
    expect(lastPuzzle(sent).puzzle.id).toBe(1);
    await fake.chrome.tabs.update(remembered, { active: true });
    await settle();
    expect(lastPuzzle(sent).tabId).toBe(remembered);
    expect(lastPuzzle(sent).puzzle.id).toBe(1); // granted: the page's key wins over the remembered sheet
    expect(lastPuzzle(sent).pageMatch.source).toBe("key");
    const beforeRevoke = sent.length;
    await fake.chrome.permissions.remove({ origins: [SITE] });
    await settle();
    // The revoke itself refreshes the tab active at that moment: 1.4.1's answer, the remembered sheet.
    const onRevoke = sent.slice(beforeRevoke).filter((m) => m.type === "puzzle");
    expect(onRevoke.at(-1)?.tabId).toBe(remembered);
    expect(onRevoke.at(-1).puzzle.id).toBe(2);
    expect(onRevoke.at(-1).pageMatch).toBeNull();
    await fake.chrome.tabs.update(plain, { active: true });
    await settle();
    expect(lastPuzzle(sent).tabId).toBe(plain);
    expect(lastPuzzle(sent).puzzle).toBeNull();
    expect(lastPuzzle(sent).pageMatch).toBeNull();
    await fake.chrome.tabs.update(remembered, { active: true });
    await settle();
    expect(lastPuzzle(sent).tabId).toBe(remembered);
    expect(lastPuzzle(sent).puzzle.id).toBe(2);
    expect(lastPuzzle(sent).pageMatch).toBeNull();
  });
});

// A press on the dashboard's own pages (the hunt list) asks nothing: they are no puzzle's page.
describe("background: a press on a dashboard page", () => {
  const press = async (url) => {
    fake.chrome.contextMenus = { onClicked: event(), create: () => {}, remove: (_id, cb) => cb?.() };
    keyTableBody = TABLE;
    const tab = fake.existing(url, { active: true });
    await start();
    const sent = connectPanel();
    await settle();
    fake.chrome.contextMenus.onClicked.fire({ menuItemId: "link-page" }, await fake.chrome.tabs.get(tab));
    await settle();
    return sent.filter((m) => m.type === "link");
  };
  it("opens no picker on the hunt list", async () => {
    expect(await press(ORIGIN + "/")).toEqual([]);
  });
  it("opens the picker on a page elsewhere", async () => {
    const links = await press("https://somewhere.example/page");
    expect(links.length).toBe(1);
    expect(links[0]).toMatchObject({ kind: "picker", url: "https://somewhere.example/page" });
  });
});

// The panel's "Remove its link": the page stops showing that puzzle at once.
describe("background: a puzzle's link removed from the picker", () => {
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  const P1 = "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV"; // P1's stored link
  const unlinkedTable = () => ({ hunts: TABLE.hunts.map((h) => ({ ...h, puzzles: h.puzzles.map((p) => (p.id === 1 ? { ...p, url: "", keys: [] } : p)) })) });
  const remembered = (id) => (fake.chrome.storage.session.data.pageTabEntries ?? []).find(([t]) => t === id)?.[1] ?? null;
  const say = async (msg) => {
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage() {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ windowId: 1, ...msg });
    await settle();
  };

  it("the page shows no puzzle once its puzzle's link is gone, and the tab is forgotten as that puzzle's page", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    const tab = fake.existing(P1, { active: true });
    fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: "P1SS", gid: 0, url: P1 }]];
    await start();
    const sent = connectPanel();
    await settle();
    expect(lastPuzzle(sent)).toMatchObject({ tabId: tab, puzzle: { id: 1 } });
    keyTableBody = unlinkedTable(); // the server's table after the removal
    await say({ type: "unlinked", tabId: tab, sheetUrl: sheet("P1SS", 0) });
    expect(lastPuzzle(sent).puzzle).toBeNull();
    expect(remembered(tab)).toBeNull();
  });

  it("a tab remembered for another puzzle stays remembered", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    const tab = fake.existing(P1, { active: true });
    fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: "P2SS", gid: 0, url: P1 }]];
    await start();
    connectPanel();
    await settle();
    keyTableBody = unlinkedTable();
    await say({ type: "unlinked", tabId: tab, sheetUrl: sheet("P1SS", 0) });
    expect(remembered(tab)).toMatchObject({ spreadsheetId: "P2SS" });
  });
});

// Finding 19a: the dashboard's "Puzzle page" link switches to a tab already on that page.
describe("background: Puzzle page reuses an open tab on the same page", () => {
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  const DASHBOARD = { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } };
  const openPage = async (puzzleUrl) => {
    fake.chrome.runtime.onMessage.fire({ action: "openPage", payload: { sheetUrl: sheet("P1SS", 0), puzzleUrl } }, DASHBOARD);
    await settle();
  };
  const created = () => fake.log.filter(([op]) => op === "create");
  const remembered = (id) => (fake.chrome.storage.session.data.pageTabEntries ?? []).find(([t]) => t === id)?.[1] ?? null;
  async function begin(...tabs) {
    fake.permit(SITES);
    keyTableBody = TABLE;
    const ids = tabs.map(([url, extra]) => fake.existing(url, extra));
    fake.existing("https://example.com/", { active: true });
    await start();
    return ids;
  }

  it("switches to an open tab on the same page, remembers it, and opens no new tab", async () => {
    const [kept] = await begin(["https://puzzleboat.com/p1/start"]);
    const sent = connectPanel();
    await settle();
    await openPage("https://puzzleboat.com/p1/start");
    expect(created()).toEqual([]);
    expect(fake.tabs.get(kept).active).toBe(true);
    expect(remembered(kept)).toMatchObject({ spreadsheetId: "P1SS", url: "https://puzzleboat.com/p1/start" });
    expect(lastPuzzle(sent)).toMatchObject({ tabId: kept, puzzle: { id: 1 } });
  });

  // The open tab can go, or move on, between finding it and switching to it: the click then opens the
  // page in a new tab as usual, and the old tab is not remembered for the clicked puzzle.
  it("opens a new tab when the open tab closed before the switch", async () => {
    const [gone] = await begin(["https://puzzleboat.com/p1/start"]);
    const update = fake.chrome.tabs.update;
    fake.chrome.tabs.update = async (id, props) => {
      if (id === gone) fake.tabs.delete(id); // closed in the gap
      return update(id, props);
    };
    await openPage("https://puzzleboat.com/p1/start");
    fake.chrome.tabs.update = update;
    expect(created().length).toBe(1);
    expect(created()[0][2]).toMatchObject({ url: "https://puzzleboat.com/p1/start", active: true });
    expect(remembered(gone)).toBeNull();
  });

  it("opens a new tab when the open tab moved to another page before the switch", async () => {
    const [moved] = await begin(["https://puzzleboat.com/p1/start"]);
    const update = fake.chrome.tabs.update;
    fake.chrome.tabs.update = async (id, props) => {
      if (id === moved) fake.tabs.get(id).url = "https://puzzleboat.com/somewhere/else"; // navigated in the gap
      return update(id, props);
    };
    await openPage("https://puzzleboat.com/p1/start");
    fake.chrome.tabs.update = update;
    expect(created().length).toBe(1);
    expect(remembered(moved)).toBeNull();
    const fresh = [...fake.tabs.values()].find((t) => t.id !== moved && t.url === "https://puzzleboat.com/p1/start");
    expect(remembered(fresh.id)).toMatchObject({ spreadsheetId: "P1SS" });
  });

  it("an open tab remembered for another puzzle is re-pointed to the clicked one, and its override dropped", async () => {
    const url = "https://puzzleboat.com/p1/start";
    fake.chrome.storage.session.data.pageTabEntries = [[100, { spreadsheetId: "P2SS", gid: "0", url }]];
    fake.chrome.storage.session.data.pageOverrideEntries = [[100, [[url, { huntUid: "h1", puzzleId: 3, sheetUrl: sheet("P3SS", 0) }]]]];
    const [kept] = await begin([url]);
    expect(kept).toBe(100);
    const sent = connectPanel();
    await settle();
    await openPage(url);
    expect(created()).toEqual([]);
    expect(remembered(kept)).toMatchObject({ spreadsheetId: "P1SS", url });
    expect((fake.chrome.storage.session.data.pageOverrideEntries ?? []).filter(([id]) => id === kept)).toEqual([]);
    expect(lastPuzzle(sent)).toMatchObject({ tabId: kept, puzzle: { id: 1 } });
  });

  it("a trailing slash or a #fragment is still the same page", async () => {
    const [kept] = await begin(["https://puzzleboat.com/p1/start/#rules"]);
    await openPage("https://puzzleboat.com/p1/start#top");
    expect(created()).toEqual([]);
    expect(fake.tabs.get(kept).active).toBe(true);
  });

  // Review fix: a click on the page's Puzzle page link shows the clicked puzzle, so an override on that
  // tab and page naming another puzzle is dropped, whether the tab was remembered or not.
  const overrideOn = (tabId) => (fake.chrome.storage.session.data.pageOverrideEntries ?? []).find(([t]) => t === tabId)?.[1] ?? [];
  const showHereOn = async (tabId, url, target) => {
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage() {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "showHere", windowId: 1, tabId, url, target });
    await settle();
  };
  const P2 = { huntUid: "h1", puzzleId: 2, sheetUrl: sheet("P2SS", 0) };
  const P1 = { huntUid: "h1", puzzleId: 1, sheetUrl: sheet("P1SS", 0) };
  it("drops an override naming another puzzle on a tab with no memory", async () => {
    const [kept] = await begin(["https://puzzleboat.com/p1/start"]);
    await showHereOn(kept, "https://puzzleboat.com/p1/start", P2);
    expect(overrideOn(kept).length).toBe(1);
    const sent = connectPanel();
    await openPage("https://puzzleboat.com/p1/start");
    expect(overrideOn(kept)).toEqual([]);
    expect(lastPuzzle(sent)).toMatchObject({ tabId: kept, puzzle: { id: 1 } });
  });
  it("drops an override naming another puzzle on a tab already remembered for the clicked puzzle", async () => {
    const [kept] = await begin(["https://puzzleboat.com/p1/start"]);
    await openPage("https://puzzleboat.com/p1/start");
    expect(remembered(kept)).toMatchObject({ spreadsheetId: "P1SS" });
    await showHereOn(kept, "https://puzzleboat.com/p1/start", { huntUid: "h1", general: true });
    expect(overrideOn(kept).length).toBe(1);
    await openPage("https://puzzleboat.com/p1/start");
    expect(overrideOn(kept)).toEqual([]);
  });
  it("keeps an override naming the clicked puzzle", async () => {
    const [kept] = await begin(["https://puzzleboat.com/p1/start"]);
    await showHereOn(kept, "https://puzzleboat.com/p1/start", P1);
    await openPage("https://puzzleboat.com/p1/start");
    expect(overrideOn(kept).length).toBe(1);
  });

  it("a different page opens a new tab", async () => {
    const [other] = await begin(["https://puzzleboat.com/p1/other"]);
    await openPage("https://puzzleboat.com/p1/start");
    expect(created().length).toBe(1);
    expect(fake.tabs.get(other).active).toBe(false);
  });

  it("a tab on that page in another window is not reused", async () => {
    const [far] = await begin(["https://puzzleboat.com/p1/start", { windowId: 2 }]);
    await openPage("https://puzzleboat.com/p1/start");
    expect(created().length).toBe(1);
    expect(created()[0][2].windowId).toBe(1);
    expect(remembered(far)).toBeNull();
  });
});

describe("background: Close solved in a tabs hunt (user, 2026-12-14)", () => {
  const pressOn = async () => {
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } });
    await settle();
  };
  const tabsSheetTabs = () => [...fake.tabs.values()].filter((t) => (t.url ?? "").includes(TABS_SS)).map((t) => t.id);

  it("closes a tab on a solved sheet, keeps one on an unsolved sheet", async () => {
    fake.existing("https://example.com/");
    const plain = fake.existing(rewritten(TABS_SS, 7));
    const kid = fake.existing(rewritten(TABS_SS, 8));
    await start();
    solvedIds.add(7);
    await pressOn();
    expect(fake.tabs.has(plain)).toBe(false);
    expect(fake.tabs.has(kid)).toBe(true);
  });

  it("two tabs on the solved sheet: one closes, the more recently used one stays", async () => {
    fake.existing("https://example.com/");
    const older = fake.existing(rewritten(TABS_SS, 7), { lastAccessed: 10 });
    const newer = fake.existing(rewritten(TABS_SS, 7), { lastAccessed: 30 });
    await start();
    solvedIds.add(7);
    await pressOn();
    expect(fake.tabs.has(older)).toBe(false);
    expect(fake.tabs.has(newer)).toBe(true);
  });

  it("keeps one tab of the spreadsheet across windows", async () => {
    fake.existing("https://example.com/");
    fake.existing(rewritten(TABS_SS, 7), { lastAccessed: 10 });
    fake.existing("https://example.org/", { windowId: 2 });
    fake.existing(rewritten(TABS_SS, 7), { windowId: 2, lastAccessed: 20 });
    await start();
    solvedIds.add(7);
    await pressOn();
    expect(tabsSheetTabs()).toHaveLength(1);
  });

  it("switched to an unsolved sheet before closing: kept", async () => {
    fake.existing("https://example.com/");
    const t = fake.existing(rewritten(TABS_SS, 7));
    fake.existing(rewritten(TABS_SS, 8));
    await start();
    solvedIds.add(7);
    const realFetch = globalThis.fetch;
    vi.stubGlobal("fetch", async (url) => {
      const u = new URL(url);
      if (u.pathname === "/api/puzzles/by-sheet" && u.searchParams.get("spreadsheet") === TABS_SS) fake.tabs.get(t).url = rewritten(TABS_SS, 8);
      return realFetch(url);
    });
    await pressOn();
    expect(fake.tabs.has(t)).toBe(true);
  });

  it("a late Close solved lookup never overwrites the puzzle of a tab that moved to another sheet", async () => {
    fake.existing("https://example.com/");
    const t = fake.existing(rewritten(TABS_SS, 7));
    await start();
    solvedIds.add(7);
    const realFetch = globalThis.fetch;
    let moved = false;
    vi.stubGlobal("fetch", async (url) => {
      const u = new URL(url);
      if (!moved && u.pathname === "/api/puzzles/by-sheet" && u.searchParams.get("spreadsheet") === TABS_SS && u.searchParams.get("gid") === "7") {
        moved = true; // the solver clicks Kid while Close solved's Plain lookup is in flight
        fake.navigate(t, rewritten(TABS_SS, 8));
        await settle(); // the tab's own Kid lookup lands first
      }
      return realFetch(url);
    });
    await pressOn();
    await settle(); // the held reply, then the rest of Close solved
    expect(moved).toBe(true);
    const entry = new Map(fake.chrome.storage.session.data.registryEntries).get(t);
    expect(entry.gid).toBe(8);
    expect(entry.id).toBe(8); // Kid, not Plain
    expect(fake.tabs.has(t)).toBe(true);
  });

  it("never closes a hunt-sheet (REFERENCE) tab of a tabs hunt", async () => {
    fake.existing("https://example.com/");
    const ref = fake.existing(rewritten(TABS_SS, 5));
    fake.existing(rewritten(TABS_SS, 8));
    await start();
    solvedIds.add(7);
    await pressOn();
    expect(fake.tabs.has(ref)).toBe(true);
  });
});

describe("background: Close solved on granted sites", () => {
  const PB = (id) => `https://puzzleboat.com/index.php?f=showPuzzle&id=${id}`;
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  const DASHBOARD = { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } };
  // TABLE with exactly `ids` solved.
  const solvedTable = (...ids) => ({ hunts: TABLE.hunts.map((h) => ({ ...h, puzzles: h.puzzles.map((p) => ({ ...p, solved: ids.includes(p.id) })) })) });
  const closeSolvedClick = async () => {
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, DASHBOARD);
    await settle();
  };
  const openPageFor = async (ss, url) => {
    fake.chrome.runtime.onMessage.fire({ action: "openPage", payload: { sheetUrl: sheet(ss, 0), puzzleUrl: url } }, DASHBOARD);
    await settle();
    return [...fake.tabs.values()].find((t) => t.url === url).id;
  };
  const open = async (url) => (await fake.chrome.tabs.create({ url, active: false })).id;

  it("closes a hand-opened page of a solved puzzle only on its stored link", async () => {
    fake.permit(SITES);
    keyTableBody = named(TABLE);
    const other = fake.existing("https://example.com/");
    await start();
    const tab = await open(PB("RMPLV") + "#top"); // the stored link, with a fragment
    const rules = await open("https://puzzleboat.com/leads/rules.html"); // its key "leads" (a name word), not the stored link
    await settle();
    keyTableBody = named(solvedTable(1));
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
    expect(fake.tabs.has(rules)).toBe(true);
    expect(fake.tabs.has(other)).toBe(true);
  });

  it("a right-click link closes only the tab it opened, never the page it was made from", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    fake.existing("https://example.com/");
    await start();
    const source = await open(PB("QWERT")); // unsolved puzzle 2's page
    await settle();
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage() {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "linked", windowId: 1, tabId: source, sheetUrl: sheet("P1SS", 0), openUrl: "https://puzzleboat.com/p1/start", pageUrl: PB("QWERT") });
    await settle();
    const created = [...fake.tabs.values()].find((t) => t.url === "https://puzzleboat.com/p1/start").id;
    solvedIds.add(1);
    keyTableBody = solvedTable(1);
    await closeSolvedClick();
    expect(fake.tabs.has(source)).toBe(true);
    expect(fake.tabs.has(created)).toBe(false);
  });

  it("a remembered tab that moved to another page keyed to its own puzzle by a name word stays open", async () => {
    fake.permit(SITES);
    keyTableBody = named(solvedTable(1));
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", "https://puzzleboat.com/p1/start");
    fake.navigate(tab, "https://puzzleboat.com/leads/rules.html"); // keys puzzle 1 by "leads"; neither its opened nor stored link
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("a remembered tab that moved to its puzzle's stored link closes", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", "https://puzzleboat.com/p1/start");
    fake.navigate(tab, PB("RMPLV"));
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
  });

  // Finding 16: a solved puzzle's other pages (HTML, solution) carry its code, an id key.
  it("a hand-opened solution page of a solved puzzle closes by its id key; a name-word page stays", async () => {
    fake.permit(SITES);
    keyTableBody = named(TABLE);
    fake.existing("https://example.com/");
    fake.chrome.storage.local.data.debugDecisions = true;
    const info = vi.spyOn(console, "info").mockImplementation(() => {});
    await start();
    const solution = await open("https://puzzleboat.com/solutions/leads_rmplv.html"); // "leads" first, then the code
    const rules = await open("https://puzzleboat.com/leads/rules.html");
    const unsolved = await open("https://puzzleboat.com/solutions/qwert.html");
    await settle();
    keyTableBody = named(solvedTable(1));
    await closeSolvedClick();
    const logged = info.mock.calls.filter(([tag, k]) => tag === "[pc]" && k === "close.item").map(([, , d]) => d);
    info.mockRestore();
    expect(fake.tabs.has(solution)).toBe(false);
    expect(fake.tabs.has(rules)).toBe(true);
    expect(fake.tabs.has(unsolved)).toBe(true);
    expect(logged.find((d) => d.tabId === solution)).toMatchObject({ kind: "keyed", verdict: "close", reason: "matches its puzzle's id key rmplv" });
  });

  it("a remembered tab that moved to its own puzzle's solution page closes", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", "https://puzzleboat.com/p1/start");
    fake.navigate(tab, "https://puzzleboat.com/solutions/rmplv.html");
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
  });

  it("a remembered tab that moved to a dashboard page stays open", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    fake.navigate(tab, ORIGIN + "/help");
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("never closes a dashboard page, even when the dashboard is listed and granted as a hunt site", async () => {
    const help = `${ORIGIN}/help/rmplv`;
    const onDashboard = solvedTable(1);
    onDashboard.hunts[0].sites = ["puzzleboat.com", "puzzbot.example"];
    onDashboard.hunts[0].puzzles[0].url = help; // even its exact stored link
    fake.permit([...SITES, "https://*.puzzbot.example/*"]);
    keyTableBody = onDashboard;
    fake.existing("https://example.com/");
    await start();
    const tab = await open(help);
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  it("a page exactly on a solved puzzle's stored link closes whatever its keys say; a link two puzzles share is kept", async () => {
    fake.permit(SITES);
    // D1: a page exactly on a stored link IS that puzzle, so the keys no longer decide there. Only a
    // link that names two puzzles (an ambiguous exact match) leaves the judge naming none.
    const table = solvedTable(1, 2, 3);
    const [p1, p2, p3] = table.hunts[0].puzzles;
    p1.url = "https://puzzleboat.com/rmplv/qwert"; // keys puzzles 1 and 2
    p2.url = PB("ZZZZZ"); // keys nothing
    p3.url = "https://puzzleboat.com/oot/younglink/hint"; // group 10, whose target is puzzle 3
    const shared = "https://puzzleboat.com/both/start";
    keyTableBody = table;
    fake.existing("https://example.com/");
    await start();
    const group = await open(p3.url);
    const both = await open(p1.url);
    const none = await open(p2.url);
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(group)).toBe(false);
    expect(fake.tabs.has(both)).toBe(false);
    expect(fake.tabs.has(none)).toBe(false);
    // Two solved puzzles share one stored link: the page names neither, so it is kept.
    const again = solvedTable(1, 2);
    again.hunts[0].puzzles[0].url = shared;
    again.hunts[0].puzzles[1].url = shared;
    keyTableBody = again;
    const two = await open(shared);
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(two)).toBe(true);
  });

  it("refetches first: a stale table never decides (newly solved closes)", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    fake.existing("https://example.com/");
    await start();
    const tab = await open(PB("RMPLV"));
    await settle();
    keyTableBody = solvedTable(1); // no board event: the cached table still says unsolved
    const before = keyFetches;
    await closeSolvedClick();
    expect(keyFetches).toBe(before + 1);
    expect(fake.tabs.has(tab)).toBe(false);
  });

  it("refetches first: a stale table never decides (no longer solved stays)", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(2);
    fake.existing("https://example.com/");
    await start();
    const tab = await open(PB("QWERT"));
    await settle();
    keyTableBody = TABLE;
    const before = keyFetches;
    await closeSolvedClick();
    expect(keyFetches).toBe(before + 1);
    expect(fake.tabs.has(tab)).toBe(true);
  });

  it("a remembered tab that moved to another puzzle's page stays open", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    fake.navigate(tab, PB("QWERT"));
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(true);
  });

  // Close solved acts only for the hunt whose board it was pressed on (the fake server's puzzles are h1's).
  const pressOn = async (uid) => {
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { ...DASHBOARD, url: `${ORIGIN}/hunts/${uid}` });
    await settle();
  };
  it("a solved puzzle's sheet closes only from its own hunt's board", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    fake.existing("https://example.com/");
    const tab = fake.existing(sheet(FILES_SS, 0));
    await start();
    solvedIds.add(5);
    await pressOn("h0");
    expect(fake.tabs.has(tab)).toBe(true);
    await pressOn("h1");
    expect(fake.tabs.has(tab)).toBe(false);
  });

  it("never closes a tabs hunt's spreadsheet, though its puzzle is solved (user, 2026-12-09)", async () => {
    // The dashboard now shows Close solved on tabs hunts too. Superseded for tabs-mode puzzle sheets
    // by the 2026-12-14 design (a tab on a solved sheet closes, but the spreadsheet always keeps a
    // tab): see "Close solved in a tabs hunt". P1SS has no sheet_mode, so it is not a tabs-mode
    // entry and stays; FILES_SS shows the press worked.
    fake.permit(SITES);
    keyTableBody = TABLE;
    fake.existing("https://example.com/");
    const shared = fake.existing(sheet("P1SS", 0));
    const own = fake.existing(sheet(FILES_SS, 0));
    await start();
    solvedIds.add(1);
    solvedIds.add(5);
    await pressOn("h1");
    expect(fake.tabs.has(shared)).toBe(true);
    expect(fake.tabs.has(own)).toBe(false);
  });

  it("a page opened for a solved puzzle closes only from its own hunt's board", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    await pressOn("h0");
    expect(fake.tabs.has(tab)).toBe(true);
    await pressOn("h1");
    expect(fake.tabs.has(tab)).toBe(false);
  });

  // The tab is remembered for one puzzle (unsolved) and still on that page, but the page is exactly the
  // stored link of a solved puzzle of the pressed hunt: the address decides.
  it("a tab remembered for an unsolved puzzle closes when its page is a solved puzzle's own link", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(2);
    solvedIds.add(2);
    fake.existing("https://example.com/");
    await start();
    const onSolved = await openPageFor("P1SS", PB("QWERT")); // remembered for P1, on P2's stored link
    const onOwn = await openPageFor("P3SS", "https://puzzleboat.com/p3/start"); // remembered for P3, unsolved, no other's page
    await pressOn("h1");
    expect(fake.tabs.has(onSolved)).toBe(false);
    expect(fake.tabs.has(onOwn)).toBe(true);
  });

  // A tab opened for one puzzle that has moved to another puzzle's page is judged by the page it shows now.
  it("a remembered tab that moved to another, solved puzzle's page closes, though its own puzzle is unsolved", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(2);
    solvedIds.add(2);
    fake.existing("https://example.com/");
    await start();
    const moved = await openPageFor("P1SS", PB("RMPLV"));
    const stayed = await openPageFor("P3SS", "https://puzzleboat.com/p3/start"); // still on its opened page, unsolved
    fake.navigate(moved, PB("QWERT")); // P2's stored link
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(moved)).toBe(false);
    expect(fake.tabs.has(stayed)).toBe(true);
  });

  it("a remembered tab moved to a page where Show its chat here names a solved puzzle closes", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(2);
    solvedIds.add(2);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    const page = "https://puzzleboat.com/island/two.html"; // keys nothing
    fake.navigate(tab, page);
    await settle();
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: () => {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "showHere", windowId: 1, tabId: tab, url: page, target: { huntUid: "h1", puzzleId: 2, sheetUrl: sheet("P2SS", 0) } });
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
  });

  it("a remembered tab moved to another solved puzzle's page closes when its own puzzle is solved too", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1, 2);
    solvedIds.add(1);
    solvedIds.add(2);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    fake.navigate(tab, PB("QWERT"));
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
  });

  it("a remembered tab still on its opened URL closes", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
  });

  // An override on a puzzle's exact stored link is dropped (the exact link wins, D1), so the rule is
  // checked on a remembered page still on the URL it was opened with, which would otherwise close.
  it("a solved puzzle's remembered page stays open when Show its chat here names an unsolved one", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1);
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const opened = "https://puzzleboat.com/p1/start";
    const tab = await openPageFor("P1SS", opened);
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage() {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "showHere", windowId: 1, tabId: tab, url: opened, target: { huntUid: "h1", puzzleId: 2, sheetUrl: sheet("P2SS", 0) } });
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(true);
    expect(fake.log.filter(([op]) => op === "remove")).toEqual([]);
  });

  // 1.5.0 (user ruling): "Show its chat here" naming the solved puzzle makes a hand-opened page its page.
  it("a hand-opened page whose Show its chat here names the solved puzzle closes; another puzzle's or General stays", async () => {
    fake.permit(SITES);
    keyTableBody = TABLE;
    fake.existing("https://example.com/");
    fake.chrome.storage.local.data.debugDecisions = true;
    const info = vi.spyOn(console, "info").mockImplementation(() => {});
    await start();
    const mine = await open("https://puzzleboat.com/island/one.html"); // no stored link, no key
    const theirs = await open("https://puzzleboat.com/island/two.html");
    const general = await open("https://puzzleboat.com/island/three.html");
    await settle();
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage() {} };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "showHere", windowId: 1, tabId: mine, url: "https://puzzleboat.com/island/one.html", target: { huntUid: "h1", puzzleId: 1, sheetUrl: sheet("P1SS", 0) } });
    port.onMessage.fire({ type: "showHere", windowId: 1, tabId: theirs, url: "https://puzzleboat.com/island/two.html", target: { huntUid: "h1", puzzleId: 2, sheetUrl: sheet("P2SS", 0) } });
    port.onMessage.fire({ type: "showHere", windowId: 1, tabId: general, url: "https://puzzleboat.com/island/three.html", target: { huntUid: "h1", general: true } });
    await settle();
    keyTableBody = solvedTable(1);
    await closeSolvedClick();
    const logged = info.mock.calls.filter(([tag, k]) => tag === "[pc]" && k === "close.item").map(([, , d]) => d);
    info.mockRestore();
    expect(fake.tabs.has(mine)).toBe(false);
    expect(fake.tabs.has(theirs)).toBe(true);
    expect(fake.tabs.has(general)).toBe(true);
    expect(logged.find((d) => d.tabId === mine)).toMatchObject({ kind: "keyed", verdict: "close", reason: "you chose this page for its puzzle" });
  });

  it("an ungranted site keeps today's rule", async () => {
    fake.permit([ORIGIN + "/*"]);
    keyTableBody = TABLE;
    solvedIds.add(1);
    fake.existing("https://example.com/");
    await start();
    const tab = await openPageFor("P1SS", PB("RMPLV"));
    fake.navigate(tab, PB("QWERT"));
    await settle();
    await closeSolvedClick();
    expect(fake.tabs.has(tab)).toBe(false);
  });

  it("a failed refetch closes no hand-opened page, and a remembered one only on its opened URL", async () => {
    fake.permit(SITES);
    keyTableBody = solvedTable(1, 2);
    solvedIds.add(1);
    solvedIds.add(2);
    fake.existing("https://example.com/");
    await start();
    const hand = await open(PB("QWERT"));
    const stayed = await openPageFor("P1SS", PB("RMPLV"));
    const moved = await openPageFor("P2SS", "https://puzzleboat.com/p2/start");
    fake.navigate(moved, PB("RMPLV"));
    await settle();
    keyStatus = 500;
    await closeSolvedClick();
    expect(fake.tabs.has(hand)).toBe(true);
    expect(fake.tabs.has(moved)).toBe(true);
    expect(fake.tabs.has(stayed)).toBe(false);
  });
});

// The user's 1.5.0 review table (stetson): one hunt on pandamagazine.com, every puzzle with a hand-set
// link. Each by-sheet answer says hunt h1.
describe("background: which chat a page shows (exact link, remembered page, shared site, fresh grants)", () => {
  const PM = "https://pandamagazine.com/island10";
  const PZ = [
    [11, "Puzzles", ["puzzle"], `${PM}/puzzle/puzzles`, "S11"],
    [12, "Flight Risk", ["flight", "risks", "rmplv"], `${PM}/puzzles/pba_flight_risks_rmplv.pdf`, "S12"],
    [13, "Missing Twins", ["missing", "nqhgs", "twins"], `${PM}/puzzles/pba_missing_twins_nqhgs.pdf`, "S13"],
    [14, "Two Face", ["face", "wkgnk"], `${PM}/puzzles/pba_two_face_wkgnk.pdf`, "S14"],
    [15, "Cherchez La Vache", ["cherchez", "gfvzi", "vache"], `${PM}/puzzles/pba_cherchez_la_vache_gfvzi.pdf`, "S15"],
    [16, "Bad Leads", ["fzghg", "leads"], `${PM}/puzzles/pba_bad_leads_fzghg.pdf`, "S16"],
  ];
  const T2 = { hunts: [{ uid: "h1", name: "1.5 Review", team: null, sites: ["pandamagazine.com"], groups: [],
    puzzles: PZ.map(([id, name, keys, url, ss], i) => ({ id, name, keys, url, url_is_guess: false, sheet_url: sheet(ss, 100 + i), solved: false })) }] };
  // An earlier run of the review, still visible: same site, same pages, its own puzzles and sheets.
  const oldHunt = (except = []) => ({ ...T2.hunts[0], uid: "h0", name: "1.4 Review",
    puzzles: T2.hunts[0].puzzles.filter((p) => !except.includes(p.id)).map((p) => ({ ...p, id: p.id + 100, sheet_url: sheet("OLD" + p.id, 0) })) });
  const CH = T2.hunts[0].puzzles[4];
  const BL = T2.hunts[0].puzzles[5];
  const CH_PDF = CH.url;
  const CH_HTML = `${PM}/index.php?f=showPuzzle&id=GFVZI`;
  const BL_PDF = BL.url;
  const GRANTS = ["https://*.pandamagazine.com/*", "https://docs.google.com/*", ORIGIN + "/*"];

  async function setup({ table = T2, permit = GRANTS } = {}) {
    for (const [id, , , , ss] of PZ) BY_SHEET[ss] = id;
    fake.permit(permit);
    keyTableBody = table;
    await start();
    const list = (await fake.chrome.tabs.create({ url: `${PM}/puzzle/puzzles`, active: true })).id;
    await settle();
    const sent = [];
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    port.onMessage.fire({ type: "get", windowId: 1 });
    await settle();
    const fire = async (m) => {
      port.onMessage.fire({ windowId: 1, ...m });
      await settle();
    };
    return { list, sent, fire };
  }
  const visit = async (tab, url) => {
    fake.navigate(tab, url);
    await settle();
  };
  const shown = (sent) => {
    const s = lastPuzzle(sent);
    return { id: s.puzzle?.id ?? null, source: s.pageMatch?.source ?? null, offerPicker: s.pageMatch?.offerPicker ?? null };
  };
  // A tab opened on Bad Leads' PDF and linked to it there ("Make this its page").
  const linkedOnBadLeads = async (fire) => {
    const t = fake.clickLink(BL_PDF);
    await settle();
    await fire({ type: "linked", tabId: t, sheetUrl: BL.sheet_url, openUrl: null, pageUrl: BL_PDF, huntUid: "h1" }); // as the panel sends it
    return t;
  };
  afterEach(() => {
    for (const [, , , , ss] of PZ) delete BY_SHEET[ss];
  });

  it("scenario D: with two hunts on the site, a tab linked in this hunt shows Cherchez on its PDF and HTML pages", async () => {
    const { sent, fire } = await setup({ table: { hunts: [T2.hunts[0], oldHunt()] } });
    const t = await linkedOnBadLeads(fire);
    await visit(t, CH_PDF);
    expect(shown(sent)).toEqual({ id: 15, source: "exact", offerPicker: false });
    expect(lastPuzzle(sent).pageMatch.matched).toEqual({ kind: "exact", puzzle_id: 15, narrowed: true });
    await visit(t, CH_HTML);
    expect(shown(sent)).toEqual({ id: 15, source: "key", offerPicker: false });
    // 2026-12-02: linking a page to this hunt's puzzle made this hunt the window's current hunt, so a
    // fresh tab in the window follows it too (before, only the linked tab did and a fresh one got the picker).
    fake.clickLink(CH_PDF);
    await settle();
    expect(shown(sent)).toEqual({ id: 15, source: "exact", offerPicker: false });
    expect(lastPuzzle(sent).pageMatch.huntUid).toBe("h1");
  });

  // 2026-12-02: was "a tab's current puzzle's hunt is preferred when it remembers none" (the tab then
  // showed h1's Cherchez). A page matched by its address is the same for every team, so it no longer says
  // which hunt the tab or the window is working in: only a board, a sheet, a linked page or a hand-chosen chat does.
  it("with two hunts on the site, a page matched by its address does not choose the hunt for the next page", async () => {
    // Only this hunt has Bad Leads, so its PDF is not ambiguous.
    const { sent } = await setup({ table: { hunts: [T2.hunts[0], oldHunt([16])] } });
    const t = fake.clickLink(BL_PDF);
    await settle();
    expect(shown(sent)).toEqual({ id: 16, source: "exact", offerPicker: false });
    expect(fake.chrome.storage.local.data.lastHunt).toBeUndefined();
    await visit(t, CH_PDF);
    expect(shown(sent)).toEqual({ id: null, source: "none", offerPicker: true });
    // Once the window has a current hunt (its board viewed), the same page is that hunt's.
    fake.clickLink(`${ORIGIN}/hunts/h1`);
    await settle();
    await fake.chrome.tabs.update(t, { active: true });
    await settle();
    expect(shown(sent)).toEqual({ id: 15, source: "exact", offerPicker: false });
  });

  it("scenario G: Show its chat here on one of a puzzle's pages, then its other page, then back", async () => {
    const { sent, fire } = await setup();
    const t = await linkedOnBadLeads(fire);
    await visit(t, CH_HTML);
    await fire({ type: "showHere", tabId: t, url: CH_HTML, target: { huntUid: "h1", puzzleId: 14, sheetUrl: T2.hunts[0].puzzles[3].sheet_url } });
    expect(shown(sent)).toEqual({ id: 14, source: "override", offerPicker: false });
    await visit(t, CH_PDF);
    expect(shown(sent)).toEqual({ id: 15, source: "exact", offerPicker: false });
    await visit(t, CH_HTML);
    expect(shown(sent)).toEqual({ id: 14, source: "override", offerPicker: false });
  });

  it("an exact stored link shows its puzzle even with an override for another puzzle there", async () => {
    const { sent, fire } = await setup();
    const t = fake.clickLink(CH_PDF);
    await settle();
    await fire({ type: "showHere", tabId: t, url: CH_PDF, target: { huntUid: "h1", puzzleId: 16, sheetUrl: BL.sheet_url } });
    expect(shown(sent)).toEqual({ id: 15, source: "exact", offerPicker: false });
  });

  it("an override left on a page that is now a puzzle's exact link is dropped, so Close solved closes it", async () => {
    const MT = T2.hunts[0].puzzles[2]; // Missing Twins
    const FR = T2.hunts[0].puzzles[1]; // Flight Risk
    const { sent, fire } = await setup();
    const t = fake.clickLink(MT.url);
    await settle();
    await fire({ type: "showHere", tabId: t, url: MT.url, target: { huntUid: "h1", puzzleId: FR.id, sheetUrl: FR.sheet_url } });
    await visit(t, MT.url + "#p2");
    expect(shown(sent)).toEqual({ id: 13, source: "exact", offerPicker: false });
    expect((fake.chrome.storage.session.data.pageOverrideEntries ?? []).filter(([id]) => id === t)).toEqual([]);
    keyTableBody = { hunts: [{ ...T2.hunts[0], puzzles: T2.hunts[0].puzzles.map((p) => ({ ...p, solved: p.id === 13 })) }] };
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } });
    await settle();
    expect(fake.tabs.has(t)).toBe(false);
  });

  it("with two hunts on the site, a press on a page the panel shows as exact carries that exact match", async () => {
    fake.chrome.contextMenus = { onClicked: event(), create: () => {}, remove: (_id, cb) => cb?.() };
    const { sent, fire } = await setup({ table: { hunts: [T2.hunts[0], oldHunt()] } });
    const t = await linkedOnBadLeads(fire);
    await visit(t, CH_PDF);
    expect(shown(sent)).toEqual({ id: 15, source: "exact", offerPicker: false });
    fake.chrome.contextMenus.onClicked.fire({ menuItemId: "link-page" }, await fake.chrome.tabs.get(t));
    await settle();
    const link = sent.filter((m) => m.type === "link").at(-1);
    expect(link.granted).toBe(true);
    expect(link.matched).toEqual({ kind: "exact", puzzle_id: 15, narrowed: true });
  });

  it("the remembered puzzle shows only on the page the tab was linked on", async () => {
    const { sent, fire } = await setup();
    const about = `${PM}/about.html`; // keys nothing, and is no puzzle's stored link
    const t = fake.clickLink(about);
    await settle();
    await fire({ type: "linked", tabId: t, sheetUrl: BL.sheet_url, openUrl: null, pageUrl: about });
    expect(shown(sent)).toEqual({ id: 16, source: "remembered", offerPicker: false });
    await visit(t, `${PM}/faq.html`);
    expect(shown(sent)).toEqual({ id: null, source: "none", offerPicker: false });
    expect(lastPuzzle(sent).state).toBe("not_puzzle");
    await visit(t, `${PM}/twins/nqhgs/face/wkgnk`); // two of this hunt's puzzles: ambiguous
    expect(shown(sent)).toEqual({ id: null, source: "none", offerPicker: true });
    await visit(t, about + "#top");
    expect(shown(sent)).toEqual({ id: 16, source: "remembered", offerPicker: false });
  });

  it("General (hunt chat) on a page shows the hunt's chat, and Close solved keeps the page", async () => {
    const { sent, fire } = await setup();
    // A remembered page for Bad Leads, opened on a page that keys it but is not its stored link.
    const page = `${PM}/puzzles/fzghg/errata.html`;
    fake.chrome.runtime.onMessage.fire({ action: "openPage", payload: { sheetUrl: BL.sheet_url, puzzleUrl: page } }, { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } });
    await settle();
    const t = [...fake.tabs.values()].find((x) => x.url === page).id;
    await fake.chrome.tabs.update(t, { active: true });
    await settle();
    expect(shown(sent).id).toBe(16);
    await fire({ type: "showHere", tabId: t, url: page, target: { huntUid: "h1", general: true } });
    const snap = lastPuzzle(sent);
    expect(snap.puzzle).toMatchObject({ hunt_chat: true, hunt_uid: "h1", channel_id: "9" });
    expect(snap.pageMatch.source).toBe("override");
    expect(targetChannel(snap.state, snap.puzzle)).toBe("9");
    solvedIds.add(16);
    keyTableBody = { hunts: [{ ...T2.hunts[0], puzzles: T2.hunts[0].puzzles.map((p) => ({ ...p, solved: p.id === 16 })) }] };
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } });
    await settle();
    expect(fake.tabs.has(t)).toBe(true);
    solvedIds.delete(16);
  });

  // Finding 17: an admin sees two teams' copies of a hunt, both holding the same exact link.
  describe("a window's current hunt", () => {
    const FR = () => T2.hunts[0].puzzles[1]; // Flight Risk
    const twoHunts = () => ({ hunts: [T2.hunts[0], oldHunt()] });
    const solvedIn = (uid, id) => ({ hunts: twoHunts().hunts.map((h) => ({ ...h, puzzles: h.puzzles.map((p) => ({ ...p, solved: h.uid === uid && p.id === id })) })) });
    // Close solved pressed on hunt `uid`'s board.
    const closeSolvedClick = async (uid = "h1") => {
      fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: `${ORIGIN}/hunts/${uid}`, tab: { id: 1, windowId: 1, index: 0 } });
      await settle();
    };

    it("a hand-opened tab on an exact link two hunts hold follows the board viewed in its window, and Close solved closes it", async () => {
      const { sent } = await setup({ table: twoHunts() });
      const board = fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const t = fake.clickLink(FR().url);
      await settle();
      expect(shown(sent)).toEqual({ id: 12, source: "exact", offerPicker: false });
      expect(lastPuzzle(sent).pageMatch.huntUid).toBe("h1");
      keyTableBody = solvedIn("h1", 12);
      await closeSolvedClick();
      expect(fake.tabs.has(t)).toBe(false);
      expect(fake.tabs.has(board)).toBe(true); // the dashboard origin never closes
    });

    // 2026-12-02: was "in a window viewing the other hunt, the same link follows that hunt" (each window
    // had its own hunt). There is one current hunt for the whole browser, the last board looked at: the
    // dashboard is often in one window and the puzzle pages in others.
    it("the board last looked at, in any window, is the hunt every window follows", async () => {
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const port2 = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent2.push(m) };
      const sent2 = [];
      fake.chrome.runtime.onConnect.fire(port2);
      port2.onMessage.fire({ type: "get", windowId: 2 });
      await fake.chrome.tabs.create({ url: `${ORIGIN}/hunts/h0`, windowId: 2, active: true });
      await settle();
      const t2 = (await fake.chrome.tabs.create({ url: FR().url, windowId: 2, active: true })).id;
      await settle();
      expect(lastPuzzle(sent2).pageMatch).toMatchObject({ source: "exact", huntUid: "h0", matched: { kind: "exact", puzzle_id: 112 } });
      // Window 1 follows h0 too now: its board there was looked at first.
      const t1 = fake.clickLink(FR().url);
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "exact", huntUid: "h0", matched: { kind: "exact", puzzle_id: 112 } });
      // 2026-12-02: was "h0's copy solved: only window 2's tab closes" (each tab judged by its window's
      // hunt). Close solved now acts for the hunt whose board it was pressed on: the address is the same
      // page for every team, so both tabs are that hunt's solved puzzle's page.
      keyTableBody = solvedIn("h0", 112);
      await closeSolvedClick("h1"); // h1's copy is unsolved: nothing closes
      expect(fake.tabs.has(t2)).toBe(true);
      expect(fake.tabs.has(t1)).toBe(true);
      await closeSolvedClick("h0");
      expect(fake.tabs.has(t2)).toBe(false);
      expect(fake.tabs.has(t1)).toBe(false);
    });

    it("a press on that tab carries the exact match of the window's current hunt", async () => {
      fake.chrome.contextMenus = { onClicked: event(), create: () => {}, remove: (_id, cb) => cb?.() };
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const t = fake.clickLink(FR().url);
      await settle();
      // The press sees the match the panel shows, not the bare ambiguous one.
      fake.chrome.contextMenus.onClicked.fire({ menuItemId: "link-page" }, await fake.chrome.tabs.get(t));
      await settle();
      expect(sent.filter((m) => m.type === "link").at(-1).matched).toEqual({ kind: "exact", puzzle_id: 12, narrowed: true });
    });

    it("a background tab loading another hunt's board does not change the window's current hunt", async () => {
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      await fake.chrome.tabs.create({ url: `${ORIGIN}/hunts/h0`, active: false });
      await settle();
      fake.clickLink(FR().url);
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "exact", huntUid: "h1" });
    });

    it("a page shown only through the preference does not re-pin the window's current hunt", async () => {
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const pdf = fake.clickLink(FR().url); // follows h1, through the preference only
      await settle();
      fake.clickLink(`${ORIGIN}/hunts/h0`); // now hunt B
      await settle();
      await fake.chrome.tabs.update(pdf, { active: true }); // back to the shared PDF
      await settle();
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
      fake.clickLink(T2.hunts[0].puzzles[2].url); // another page both hunts hold
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "exact", huntUid: "h0" });
    });

    // 2026-12-02: was "... and Close solved keeps it". The panel still cannot say whose chat to show, but
    // Close solved is pressed on a hunt's board, and the page is that hunt's solved puzzle's link.
    it("with no current hunt the page stays ambiguous, and Close solved closes it only for the hunt whose copy is solved", async () => {
      const { sent } = await setup({ table: twoHunts() });
      const t = fake.clickLink(FR().url);
      await settle();
      expect(shown(sent)).toEqual({ id: null, source: "none", offerPicker: true });
      keyTableBody = solvedIn("h1", 12);
      await closeSolvedClick("h0"); // the other team's copy is unsolved
      expect(fake.tabs.has(t)).toBe(true);
      await closeSolvedClick("h1");
      expect(fake.tabs.has(t)).toBe(false);
    });

    // Finding 22: the window follows the other team's hunt, so the panel shows that team's copy on the
    // puzzle's HTML page; Close solved on this team's board still closes it once this team's copy is solved.
    it("Close solved on a board closes that hunt's solved puzzle's other page, whichever hunt the window follows", async () => {
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h0`);
      await settle();
      const t = fake.clickLink(CH_HTML);
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "key", huntUid: "h0", matched: { kind: "puzzle", puzzle_id: 115 } });
      keyTableBody = solvedIn("h1", 15);
      await closeSolvedClick("h0"); // h0's copy is unsolved
      expect(fake.tabs.has(t)).toBe(true);
      await closeSolvedClick("h1");
      expect(fake.tabs.has(t)).toBe(false);
    });

    // The dashboard is a single-page app: the message's own address can still be the page it was first
    // loaded on (the hunt list, another hunt's board). The board the tab shows now is the one pressed.
    it("Close solved acts for the board its tab shows now, not the address the dashboard was loaded on", async () => {
      await setup({ table: twoHunts() });
      const board = fake.clickLink(`${ORIGIN}/`); // loaded on the hunt list ...
      await settle();
      const t = fake.clickLink(FR().url);
      await settle();
      keyTableBody = solvedIn("h1", 12);
      const pressFrom = async (now, loadedOn) => {
        fake.tabs.get(board).url = now; // ... then moved inside the app to a board
        fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: loadedOn, tab: { id: board, windowId: 1, index: 0 } });
        await settle();
      };
      await pressFrom(`${ORIGIN}/hunts/h0`, `${ORIGIN}/hunts/h1`); // h0's board, though loaded on h1's
      expect(fake.tabs.has(t)).toBe(true); // h0's copy is unsolved
      await pressFrom(`${ORIGIN}/hunts/h1`, `${ORIGIN}/`); // h1's board, though loaded on the hunt list
      expect(fake.tabs.has(t)).toBe(false);
    });

    it("Close solved on a board leaves a page only another hunt holds, even when that hunt's puzzle is solved", async () => {
      // Only h0 has Bad Leads.
      const only = (solved) => ({ hunts: [
        { ...T2.hunts[0], puzzles: T2.hunts[0].puzzles.filter((p) => p.id !== 16) },
        { ...oldHunt(), puzzles: oldHunt().puzzles.map((p) => ({ ...p, solved: solved && p.id === 116 })) },
      ] });
      await setup({ table: only(false) });
      const t = fake.clickLink(BL_PDF);
      await settle();
      keyTableBody = only(true);
      await closeSolvedClick("h1");
      expect(fake.tabs.has(t)).toBe(true);
      await closeSolvedClick("h0");
      expect(fake.tabs.has(t)).toBe(false);
    });

    // The picker's hunt follows the window's current hunt: on a press, and on "Not this puzzle?" for a
    // page that hunt does not know (its match is none, so the hint is all the picker has to go on).
    it("a press, and a page the current hunt does not know, carry the window's current hunt as the picker's hint", async () => {
      fake.chrome.contextMenus = { onClicked: event(), create: () => {}, remove: (_id, cb) => cb?.() };
      const only = { hunts: [T2.hunts[0], { ...oldHunt(), puzzles: oldHunt().puzzles.filter((p) => p.id === 112) }] }; // h0 knows Flight Risk only
      const { sent } = await setup({ table: only });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      fake.clickLink(`${ORIGIN}/hunts/h0`); // the last hunt selected
      await settle();
      const t = fake.clickLink(CH_PDF); // h1's Cherchez; h0 does not know it
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "none", huntUid: "h0" });
      fake.chrome.contextMenus.onClicked.fire({ menuItemId: "link-page" }, await fake.chrome.tabs.get(t));
      await settle();
      expect(sent.filter((m) => m.type === "link").at(-1).hintUid).toBe("h0");
    });

    // A window with no current hunt of its own (a new window, a restarted browser) follows the hunt last
    // selected anywhere, while the solver can still see that hunt; one they have lost is not followed.
    const inWindow2 = async (url) => {
      const sent2 = [];
      const port2 = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent2.push(m) };
      fake.chrome.runtime.onConnect.fire(port2);
      port2.onMessage.fire({ type: "get", windowId: 2 });
      await fake.chrome.tabs.create({ url, windowId: 2, active: true });
      await settle();
      return sent2;
    };
    it("a new window follows the hunt last selected in another window", async () => {
      await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      fake.clickLink(`${ORIGIN}/hunts/h0`); // the last hunt selected
      await settle();
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
      const sent2 = await inWindow2(FR().url);
      expect(lastPuzzle(sent2).pageMatch).toMatchObject({ source: "exact", huntUid: "h0", matched: { kind: "exact", puzzle_id: 112 } });
      // The new window has no current hunt of its own: only the fallback chose.
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
    });
    it("a restarted browser's first window follows the stored last hunt", async () => {
      fake.chrome.storage.local.data.lastHunt = "h1";
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(FR().url);
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "exact", huntUid: "h1", matched: { kind: "exact", puzzle_id: 12 } });
    });
    it("a last hunt the solver can no longer see is not followed, and nothing stands in for it", async () => {
      fake.chrome.storage.local.data.lastHunt = "gone"; // not in the key table any more
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(FR().url);
      await settle();
      expect(shown(sent)).toEqual({ id: null, source: "none", offerPicker: true });
      expect(lastPuzzle(sent).pageMatch.huntUid).toBeNull();
    });

    // The user's rules (2026-12-02): the hunt is the one whose board was last looked at, and on that hunt's
    // own site only its chat shows. A page opened for another hunt's puzzle shows nothing while the window
    // follows this one (and is not forgotten); a puzzle's sheet always shows its own chat; neither selects a hunt.
    it("a page opened for another hunt's puzzle shows nothing until its hunt is current again; its sheet shows its chat; neither selects a hunt", async () => {
      const only = { hunts: [T2.hunts[0], oldHunt([16])] }; // only h1 has Bad Leads
      const { sent } = await setup({ table: only });
      const boardH1 = fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      fake.chrome.runtime.onMessage.fire(
        { action: "openPage", payload: { sheetUrl: BL.sheet_url, puzzleUrl: BL_PDF } },
        { id: "ext", url: `${ORIGIN}/hunts/h1`, tab: { id: boardH1, windowId: 1, index: 0 } },
      );
      await settle();
      const opened = [...fake.tabs.values()].find((x) => x.url === BL_PDF).id;
      expect(lastPuzzle(sent)).toMatchObject({ tabId: opened, puzzle: { id: 16 } });
      const boardH0 = fake.clickLink(`${ORIGIN}/hunts/h0`); // the hunt now selected
      await settle();
      await fake.chrome.tabs.update(opened, { active: true }); // the page opened for h1's puzzle
      await settle();
      expect(lastPuzzle(sent)).toMatchObject({ tabId: opened, puzzle: null });
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
      expect((fake.chrome.storage.session.data.pageTabEntries ?? []).some(([id]) => id === opened)).toBe(true); // not forgotten
      fake.clickLink(BL.sheet_url); // h1's puzzle's sheet
      await settle();
      expect(lastPuzzle(sent).puzzle).toMatchObject({ id: 16, hunt_uid: "h1" });
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
      fake.clickLink(FR().url); // a page both hunts hold still follows h0
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "exact", huntUid: "h0", matched: { kind: "exact", puzzle_id: 112 } });
      expect(fake.tabs.has(boardH0)).toBe(true);
      await fake.chrome.tabs.update(boardH1, { active: true }); // back to h1's board
      await settle();
      await fake.chrome.tabs.update(opened, { active: true });
      await settle();
      expect(lastPuzzle(sent)).toMatchObject({ tabId: opened, puzzle: { id: 16 } });
    });

    it("Show its chat here for another hunt's puzzle shows nothing until its hunt is current again", async () => {
      const { sent, fire } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const about = `${PM}/about.html`; // a page neither hunt knows
      const t = fake.clickLink(about);
      await settle();
      await fire({ type: "showHere", tabId: t, url: about, target: { huntUid: "h1", puzzleId: 15, sheetUrl: CH.sheet_url } });
      expect(lastPuzzle(sent)).toMatchObject({ tabId: t, puzzle: { id: 15 } });
      const boardH0 = fake.clickLink(`${ORIGIN}/hunts/h0`);
      await settle();
      await fake.chrome.tabs.update(t, { active: true });
      await settle();
      expect(lastPuzzle(sent)).toMatchObject({ tabId: t, puzzle: null });
      expect((fake.chrome.storage.session.data.pageOverrideEntries ?? []).some(([id]) => id === t)).toBe(true); // kept
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      await fake.chrome.tabs.update(t, { active: true });
      await settle();
      expect(lastPuzzle(sent)).toMatchObject({ tabId: t, puzzle: { id: 15 } });
      expect(fake.tabs.has(boardH0)).toBe(true);
    });

    // The user's report: a page with "Show its chat here" for h1's puzzle, shown again (a reload) while
    // h0 is the hunt, pulled every window back to h1. The choice selects its hunt once, when it is made.
    it("showing a chosen chat again does not select its hunt", async () => {
      const { sent, fire } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const about = `${PM}/about.html`;
      const t = fake.clickLink(about);
      await settle();
      await fire({ type: "showHere", tabId: t, url: about, target: { huntUid: "h1", puzzleId: 15, sheetUrl: CH.sheet_url } });
      fake.clickLink(`${ORIGIN}/hunts/h0`); // the hunt now
      await settle();
      await fake.chrome.tabs.update(t, { active: true });
      await settle();
      await visit(t, about + "#again"); // reloaded
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
      expect(lastPuzzle(sent)).toMatchObject({ tabId: t, puzzle: null });
    });

    // On a site only the other hunt lists, its chosen chat is shown while this hunt is current (nothing of
    // this hunt's to protect there), and showing it still selects nothing.
    it("a chosen chat on a site only its own hunt lists shows without selecting its hunt", async () => {
      const table = { hunts: [{ ...T2.hunts[0], sites: ["pandamagazine.com", "extra.example"] }, oldHunt()] };
      const { sent, fire } = await setup({ table, permit: [...GRANTS, "https://*.extra.example/*"] });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const page = "https://extra.example/notes";
      const t = fake.clickLink(page);
      await settle();
      await fire({ type: "showHere", tabId: t, url: page, target: { huntUid: "h1", puzzleId: 15, sheetUrl: CH.sheet_url } });
      fake.clickLink(`${ORIGIN}/hunts/h0`); // the hunt now
      await settle();
      await fake.chrome.tabs.update(t, { active: true });
      await settle();
      await visit(t, page + "#again"); // reloaded
      expect(lastPuzzle(sent)).toMatchObject({ tabId: t, puzzle: { id: 15 } });
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h0");
    });

    it("choosing a chat in the picker selects its hunt, there and then", async () => {
      const { sent, fire } = await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h0`);
      await settle();
      const about = `${PM}/about.html`;
      const t = fake.clickLink(about);
      await settle();
      await fire({ type: "showHere", tabId: t, url: about, target: { huntUid: "h1", puzzleId: 15, sheetUrl: CH.sheet_url } });
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h1");
      expect(lastPuzzle(sent)).toMatchObject({ tabId: t, puzzle: { id: 15 } });
    });

    // The user's report (Firefox, dashboard in one window, a page in another): the page showed no chat,
    // rightly, but the unread list above it was still the other hunt's.
    it("a tab that shows no chat lists the current hunt's unread, not the hunt its panel last showed", async () => {
      huntChannels = [{ channel_id: "31", name: "In h1", unread: 2, last: { id: "5" } }];
      huntChannelsH0 = [{ channel_id: "41", name: "In h0", unread: 1, last: { id: "6" } }];
      await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const about = `${PM}/about.html`; // a page neither hunt knows: no chat
      const sent2 = await inWindow2(about);
      const unread = () => [...sent2].reverse().find((m) => m.type === "unread");
      expect(unread().huntUid).toBe("h1");
      fake.clickLink(`${ORIGIN}/hunts/h0`); // window 1 moves to h0
      await settle();
      expect(unread().huntUid).toBe("h0");
      expect(unread().rows.map((r) => r.channel_id ?? r.channelId)).toEqual(["41"]);
    });

    it("selecting a hunt in one window redraws a window that follows it, at once", async () => {
      await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      const sent2 = await inWindow2(FR().url); // no hunt of its own: follows h1
      expect(lastPuzzle(sent2).pageMatch).toMatchObject({ source: "exact", huntUid: "h1" });
      fake.clickLink(`${ORIGIN}/hunts/h0`); // window 1 selects h0; nothing happens in window 2
      await settle();
      expect(lastPuzzle(sent2).pageMatch).toMatchObject({ source: "exact", huntUid: "h0", matched: { kind: "exact", puzzle_id: 112 } });
    });

    it("is stored in session storage, and a restarted worker uses the stored one", async () => {
      await setup({ table: twoHunts() });
      fake.clickLink(`${ORIGIN}/hunts/h1`);
      await settle();
      expect(fake.chrome.storage.local.data.lastHunt).toBe("h1");
    });

    it("a restarted worker follows the window's stored current hunt", async () => {
      fake.chrome.storage.local.data.lastHunt = "h0";
      const { sent } = await setup({ table: twoHunts() });
      fake.clickLink(FR().url);
      await settle();
      expect(lastPuzzle(sent).pageMatch).toMatchObject({ source: "exact", huntUid: "h0" });
    });
  });

  // Finding 20: General (hunt chat) chosen on a page that is an exact link in two hunts (so ambiguous, and
  // the picker offers General) reverted on the next refresh: the General entry's hunt then preferred one
  // holder, the page became "exact", which outranks an override, and the exact-shadow cleanup deleted it.
  it("General on a page two hunts hold as an exact link sticks through a re-ask, a tab switch and a reload", async () => {
    const LIST = `${PM}/puzzle/puzzles`; // Puzzles' stored link in both hunts
    const { list, sent, fire } = await setup({ table: { hunts: [T2.hunts[0], oldHunt()] } });
    expect(shown(sent)).toEqual({ id: null, source: "none", offerPicker: true });
    await fire({ type: "showHere", tabId: list, url: LIST, target: { huntUid: "h1", general: true } });
    const general = () => {
      const snap = lastPuzzle(sent);
      expect(snap.tabId).toBe(list);
      expect(snap.puzzle).toMatchObject({ hunt_chat: true, hunt_uid: "h1", channel_id: "9" });
      expect(snap.pageMatch.source).toBe("override");
    };
    general();
    await fire({ type: "get" }); // the panel asks again
    general();
    const other = fake.clickLink("https://example.com/");
    await settle();
    await fake.chrome.tabs.update(list, { active: true }); // switch back
    await settle();
    general();
    await visit(list, LIST + "#top"); // a reload (same page)
    general();
    expect((fake.chrome.storage.session.data.pageOverrideEntries ?? []).filter(([id]) => id === list).length).toBe(1);
    // Close solved agrees: the page shows General, so Puzzles being solved does not close it.
    keyTableBody = { hunts: [{ ...T2.hunts[0], puzzles: T2.hunts[0].puzzles.map((p) => ({ ...p, solved: p.id === 11 })) }, oldHunt()] };
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } });
    await settle();
    expect(fake.tabs.has(list)).toBe(true);
    expect(fake.tabs.has(other)).toBe(true);
  });

  it("a site granted without an onAdded event is recognised on the next refresh", async () => {
    const { list, sent } = await setup({ permit: [ORIGIN + "/*", "https://docs.google.com/*"] });
    await visit(list, CH_PDF);
    expect(lastPuzzle(sent).pageMatch).toBeNull(); // not granted yet: 1.4.1's behaviour
    // Options granted it, but this browser never told the background (Firefox, finding 10).
    fake.permit(GRANTS);
    await visit(list, CH_HTML);
    expect(shown(sent)).toEqual({ id: 15, source: "key", offerPicker: false });
  });
});

// R-F: an optional decision log, switched on by chrome.storage.local `debugDecisions` (default off).
describe("background: decision log (R-F)", () => {
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  const DASHBOARD = { id: "ext", url: ORIGIN + "/hunts/h1", tab: { id: 1, windowId: 1, index: 0 } };
  const solvedTable = (...ids) => ({ hunts: TABLE.hunts.map((h) => ({ ...h, puzzles: h.puzzles.map((p) => ({ ...p, solved: ids.includes(p.id) })) })) });
  let info;
  beforeEach(() => {
    info = vi.spyOn(console, "info").mockImplementation(() => {});
  });
  afterEach(() => info.mockRestore());
  const lines = (kind) => info.mock.calls.filter(([tag, k]) => tag === "[pc]" && k === kind).map(([, , data]) => data);
  const pcLines = () => info.mock.calls.filter(([tag]) => tag === "[pc]");

  // A fold, then a Close solved that keeps a remembered page moved to another page keyed to its puzzle.
  const foldAndCloseSolved = async () => {
    fake.permit(SITES);
    keyTableBody = named(solvedTable(1));
    solvedIds.add(1);
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    await start();
    const dup = fake.clickLink(sheet(HUNT_SS, 5), rewritten(HUNT_SS, 5));
    await settle();
    fake.chrome.runtime.onMessage.fire({ action: "openPage", payload: { sheetUrl: sheet("P1SS", 0), puzzleUrl: "https://puzzleboat.com/p1/start" } }, DASHBOARD);
    await settle();
    const page = [...fake.tabs.values()].find((t) => t.url === "https://puzzleboat.com/p1/start").id;
    fake.navigate(page, "https://puzzleboat.com/leads/rules.html");
    await settle();
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, DASHBOARD);
    await settle();
    return { ref, dup, page };
  };

  it("logs nothing while the flag is off", async () => {
    const { dup, page } = await foldAndCloseSolved();
    expect(fake.tabs.has(dup)).toBe(false); // the fold happened
    expect(fake.tabs.has(page)).toBe(true); // Close solved ran and kept the page
    expect(pcLines()).toEqual([]);
  });

  it("with the flag on, a fold and a Close-solved keep each emit one line with a reason", async () => {
    fake.chrome.storage.local.data.debugDecisions = true;
    const { ref, dup, page } = await foldAndCloseSolved();
    expect(lines("fold.folded")).toEqual([{ tabId: dup, into: ref, reason: "duplicate of an already-open sheet" }]);
    const kept = lines("close.item").filter((d) => d.tabId === page);
    expect(kept).toEqual([{ kind: "page", tabId: page, url: "https://puzzleboat.com/leads/rules.html", verdict: "keep", reason: "not on its opened URL, stored link or id key" }]);
    expect(lines("close.table")).toEqual([{ fresh: true, hunts: 1 }]);
    expect(lines("match").some((d) => d.url === "https://puzzleboat.com/leads/rules.html" && d.source === "key" && d.kind === "puzzle" && d.huntUid === "h1" && d.puzzleId === 1)).toBe(true);
  });

  it("logs what Close solved really closed, and no address carries its query or fragment", async () => {
    fake.chrome.storage.local.data.debugDecisions = true;
    fake.permit(SITES);
    keyTableBody = named(TABLE);
    fake.existing("https://example.com/");
    await start();
    const PB1 = "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV";
    // Both tabs on the stored link are already open (not new tabs), so neither is folded into the other
    // as a duplicate puzzle page (finding 19b).
    const tab = fake.existing(PB1 + "#top");
    const kept = (await fake.chrome.tabs.create({ url: "https://puzzleboat.com/leads/rules.html?sid=s3cret", active: false })).id;
    // A second page on the stored link whose removal the browser refuses: judged "close", not closed.
    const stuck = fake.existing(PB1);
    await settle();
    const remove = fake.chrome.tabs.remove;
    fake.chrome.tabs.remove = async (id) => (id === stuck ? Promise.reject(new Error("tab is being dragged")) : remove(id));
    keyTableBody = named(solvedTable(1));
    fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, DASHBOARD);
    await settle();
    expect(fake.tabs.has(tab)).toBe(false);
    expect(fake.tabs.has(kept)).toBe(true);
    expect(fake.tabs.has(stuck)).toBe(true);
    expect(lines("close.item").find((d) => d.tabId === stuck)?.verdict).toBe("close");
    expect(lines("close.closed")).toEqual([{ tabIds: [tab] }]);
    expect(lines("close.item").filter((d) => d.tabId === tab)).toEqual([{ kind: "keyed", tabId: tab, url: "https://puzzleboat.com/index.php", query: true, verdict: "close", reason: expect.any(String) }]);
    expect(lines("match").some((d) => d.url === "https://puzzleboat.com/leads/rules.html" && d.query === true)).toBe(true);
    for (const [, , data] of pcLines()) {
      if (typeof data?.url === "string") expect(data.url).not.toMatch(/[?#]/);
    }
  });

  it("follows the flag as it changes (storage.onChanged)", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing("https://example.com/");
    await start();
    fake.chrome.storage.local.data.debugDecisions = true;
    fake.chrome.storage.onChanged.fire({ debugDecisions: { newValue: true, oldValue: undefined } }, "local");
    const dup = fake.clickLink(sheet(HUNT_SS, 5), rewritten(HUNT_SS, 5));
    await settle();
    expect(lines("fold.folded")).toEqual([{ tabId: dup, into: ref, reason: "duplicate of an already-open sheet" }]);
    fake.chrome.storage.onChanged.fire({ debugDecisions: { newValue: false, oldValue: true } }, "local");
    info.mockClear();
    const dup2 = fake.clickLink(sheet(HUNT_SS, 5), rewritten(HUNT_SS, 5));
    await settle();
    expect(fake.tabs.has(dup2)).toBe(false);
    expect(pcLines()).toEqual([]);
  });
});

// Puzzle Chat 1.9: what a saved link shows, whose page a page is, and what a press offers.
describe("background: linking a page (1.9)", () => {
  const SITES = [ORIGIN + "/*", "https://*.puzzleboat.com/*"];
  const P1 = "https://puzzleboat.com/index.php?f=showPuzzle&id=RMPLV";
  const P2 = "https://puzzleboat.com/index.php?f=showPuzzle&id=QWERT";
  const NEW = "https://puzzleboat.com/fresh/page";
  const ROUND = "https://puzzleboat.com/rounds/garden";
  // TABLE with changes: `puzzles`/`groups` map an id to fields to set; `add` is more groups.
  const tableWith = ({ puzzles = {}, groups = {}, add = [] } = {}) => ({
    hunts: TABLE.hunts.map((h) => ({
      ...h,
      puzzles: h.puzzles.map((p) => ({ ...p, ...puzzles[p.id] })),
      groups: [...h.groups.map((g) => ({ ...g, ...groups[g.id] })), ...add],
    })),
  });
  const roundTable = (more = {}) => tableWith({ ...more, groups: { 10: { url: ROUND } } });
  let port;
  let sent;
  async function openOn(url, { permit = SITES, table = TABLE, tab = null } = {}) {
    fake.permit(permit);
    keyTableBody = table;
    fake.chrome.commands = { onCommand: event() };
    const tabId = tab ?? fake.existing(url, { active: true });
    await start();
    sent = [];
    port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    await tell({ type: "get" });
    return tabId;
  }
  const tell = async (msg) => {
    port.onMessage.fire({ windowId: 1, ...msg });
    await settle();
  };
  const press = async () => {
    const [tab] = await fake.chrome.tabs.query({ active: true, windowId: 1 });
    fake.chrome.commands.onCommand.fire("link-page", tab);
    await settle();
    return [...sent].reverse().find((m) => m.type === "link");
  };
  const showing = () => lastPuzzle(sent);
  const linked = (tabId, more) => tell({ type: "linked", tabId, huntUid: "h1", openUrl: null, sheetUrl: null, ...more });

  describe("a press", () => {
    it("on another page than the one the tab was linked on opens the list", async () => {
      const site = "https://elsewhere.example";
      const tab = fake.existing(site + "/a", { active: true });
      fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: "P1SS", gid: "0", url: site + "/a" }]];
      await openOn(null, { tab });
      expect(await press()).toMatchObject({ kind: "relink", linkedTo: "P1", linkedGroup: false });
      fake.navigate(tab, site + "/b");
      await settle();
      expect((await press()).kind).toBe("picker");
      fake.navigate(tab, site + "/a#top");
      await settle();
      expect((await press()).kind).toBe("relink");
    });
    it("on a stored link says whose it is, remembered or not; a key match opens the list", async () => {
      const tab = await openOn(P2);
      expect(await press()).toMatchObject({ kind: "relink", linkedTo: "P2", linkedGroup: false });
      fake.navigate(tab, P2 + "&part=2");
      await settle();
      expect((await press()).kind).toBe("picker");
    });
    it("on a group's page names the group, even where a puzzle has the same link", async () => {
      groupChats = { 10: groupChat(10, "Garden", "70") };
      await openOn(ROUND, { table: tableWith({ groups: { 10: { url: ROUND, name: "Garden", kind: "capstone" } }, puzzles: { 2: { url: ROUND } } }) });
      expect(await press()).toMatchObject({ kind: "relink", linkedTo: "Garden", linkedGroup: true, linkedKind: "capstone" });
    });
  });

  describe("a press on a site not allowed", () => {
    const AT = "https://elsewhere.example/round";
    const NONE = { permit: [ORIGIN + "/*"] };
    it("on a puzzle's stored link shows its chat, and keeps saying what it is linked to", async () => {
      const tab = await openOn(AT, { ...NONE, table: tableWith({ puzzles: { 2: { url: AT } } }) });
      expect(showing().state).toBe("not_puzzle");
      expect(await press()).toMatchObject({ kind: "relink", linkedTo: "P2", linkedGroup: false });
      expect(showing()).toMatchObject({ state: "chat", puzzle: { id: 2 } });
      expect(fake.chrome.storage.session.data.pageTabEntries.map(([id, e]) => [id, e.spreadsheetId, e.url])).toEqual([[tab, "P2SS", AT]]);
    });
    it("on a group's page shows the group's chat", async () => {
      groupChats = { 10: groupChat(10, "Garden", "70") };
      await openOn(AT, { ...NONE, table: tableWith({ groups: { 10: { url: AT } } }) });
      await press();
      expect(showing()).toMatchObject({ state: "chat", puzzle: { channel_id: "70" } });
    });
    it("in a tab last remembered for another page shows this page's", async () => {
      const tab = fake.existing("https://elsewhere.example/a", { active: true });
      fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: "P1SS", gid: "0", url: "https://elsewhere.example/a" }]];
      await openOn(null, { ...NONE, tab, table: tableWith({ puzzles: { 2: { url: AT } } }) });
      fake.navigate(tab, AT);
      await settle();
      await press();
      expect(showing().puzzle.id).toBe(2);
    });
    it("on a page with no link remembers nothing", async () => {
      await openOn(AT, NONE);
      expect((await press()).kind).toBe("picker");
      expect(showing().state).toBe("not_puzzle");
      expect(fake.chrome.storage.session.data.pageTabEntries ?? []).toEqual([]);
    });
  });

  describe("a saved link", () => {
    it("shows at once, before the links are read again, and a table loaded since decides", async () => {
      const tab = await openOn(P1);
      expect(showing().puzzle.id).toBe(1);
      let release;
      keyGate = (r) => (release = r);
      await linked(tab, { puzzleId: 2, name: "P2", sheetUrl: sheet("P2SS", 0), pageUrl: P1, clearPuzzleIds: [1] });
      expect(showing().puzzle.id).toBe(2);
      release(); // it says the page is P1's after all (someone moved it back since)
      await settle();
      expect(showing().puzzle.id).toBe(1);
    });
    it("holds while the links cannot be read, until they can", async () => {
      const tab = await openOn(P1);
      keyStatus = 500;
      await linked(tab, { puzzleId: 2, name: "P2", sheetUrl: sheet("P2SS", 0), pageUrl: P1, clearPuzzleIds: [1] });
      expect(showing().puzzle.id).toBe(2);
      fake.chrome.tabs.update(tab, { url: P1 });
      await settle();
      expect(showing().puzzle.id).toBe(2);
    });
    it("is not undone by links asked for before the save", async () => {
      const tab = await openOn(P1);
      const held = [];
      keyGate = (r) => held.push(r);
      fake.chrome.permissions.onAdded.fire({ origins: ["https://*.other.example/*"] }); // asks for the links
      await settle();
      expect(held).toHaveLength(1);
      keyGate = null;
      keyStatus = 500; // the load after the save fails
      // The old answer lands while the save is being noted, before its own load begins.
      const get = fake.chrome.tabs.get;
      fake.chrome.tabs.get = async (id) => {
        held.splice(0).forEach((r) => r());
        await new Promise((r) => setTimeout(r, 5));
        return get(id);
      };
      await linked(tab, { puzzleId: 2, name: "P2", sheetUrl: sheet("P2SS", 0), pageUrl: P1, clearPuzzleIds: [1] });
      expect(showing().puzzle.id).toBe(2);
    });
    it("shows a puzzle that has no sheet, on an allowed site and on another", async () => {
      const tab = await openOn(NEW, { table: tableWith({ puzzles: { 2: { sheet_url: null } } }) });
      expect(showing().state).toBe("not_puzzle");
      keyStatus = 500;
      await linked(tab, { puzzleId: 2, name: "P2", pageUrl: NEW });
      expect(showing().puzzle.id).toBe(2);
    });
    it("shows a puzzle that has no sheet on a site not allowed", async () => {
      const url = "https://elsewhere.example/a";
      const tab = await openOn(url, { permit: [ORIGIN + "/*"] });
      await linked(tab, { puzzleId: 2, name: "P2", pageUrl: url });
      expect(showing().puzzle.id).toBe(2);
      expect((await press()).linkedTo).toBe("P2");
    });
    it("beats a chat chosen for the page before", async () => {
      const tab = await openOn(NEW);
      await tell({ type: "showHere", tabId: tab, url: NEW, target: { huntUid: "h1", puzzleId: 1, sheetUrl: sheet("P1SS", 0) } });
      expect(showing().puzzle.id).toBe(1);
      groupChats = { 10: groupChat(10, "Garden", "70") };
      await linked(tab, { groupId: 10, name: "Garden", pageUrl: NEW });
      expect(showing().puzzle.channel_id).toBe("70");
    });
    it("removed from a page shows there no more, for a group too", async () => {
      groupChats = { 10: groupChat(10, "Garden", "70") };
      const tab = await openOn(NEW);
      await linked(tab, { groupId: 10, name: "Garden", pageUrl: NEW });
      expect(showing().puzzle.channel_id).toBe("70");
      keyStatus = 500;
      await tell({ type: "unlinked", tabId: tab, huntUid: "h1", groupId: 10, sheetUrl: null });
      expect(showing().state).toBe("not_puzzle");
    });
  });

  describe("a group's page", () => {
    beforeEach(() => {
      groupChats = { 10: groupChat(10, "Garden", "70") };
    });
    it("shows the group's chat, and a puzzle's only where the solver chose it", async () => {
      const tab = await openOn(ROUND, { table: roundTable({ puzzles: { 2: { url: ROUND } } }) });
      expect(showing()).toMatchObject({ state: "chat", puzzle: { channel_id: "70", group_chat: true }, pageMatch: { source: "group" } });
      await tell({ type: "showHere", tabId: tab, url: ROUND, target: { huntUid: "h1", puzzleId: 2, sheetUrl: sheet("P2SS", 0) } });
      expect(showing().puzzle.id).toBe(2);
      await tell({ type: "showHere", tabId: tab, url: ROUND, target: { huntUid: "h1", groupId: 10 } });
      expect(showing().puzzle.channel_id).toBe("70");
    });
    it("goes on showing it when a puzzle is linked there too", async () => {
      const tab = await openOn(ROUND, { table: roundTable() });
      await linked(tab, { puzzleId: 2, name: "P2", sheetUrl: sheet("P2SS", 0), pageUrl: ROUND });
      expect(showing().puzzle.channel_id).toBe("70");
    });
    it("keeps a puzzle's chat chosen there when that puzzle is then linked there", async () => {
      const tab = await openOn(ROUND, { table: roundTable() });
      const target = { huntUid: "h1", puzzleId: 2, sheetUrl: sheet("P2SS", 0) };
      await tell({ type: "showHere", tabId: tab, url: ROUND, target });
      await linked(tab, { puzzleId: 2, name: "P2", sheetUrl: sheet("P2SS", 0), pageUrl: ROUND });
      expect(showing().puzzle.id).toBe(2);
    });
    it("with no chat yet says so, offers no reply, and asks again", async () => {
      groupChats = { 10: groupChat(10, "Garden", null) };
      const tab = await openOn(ROUND, { table: roundTable() });
      expect(showing().state).toBe("no_channel");
      expect(targetChannel(showing().state, showing().puzzle)).toBeNull();
      groupChats = { 10: groupChat(10, "Garden", "70") };
      fake.navigate(tab, ROUND);
      await settle();
      expect(showing().puzzle.channel_id).toBe("70");
    });
    it("with no chat of its own shows its target's", async () => {
      groupChats = { 10: { id: 3, name: "P3", solved: false, channel_id: "23", hunt_uid: "h1", group_id: 10 } };
      await openOn(ROUND, { table: roundTable() });
      expect(showing().puzzle).toMatchObject({ id: 3, channel_id: "23" });
    });
    it("moving from a puzzle's page blanks the panel before the group's chat arrives", async () => {
      const tab = await openOn(P1, { table: roundTable() });
      const from = sent.length;
      fake.navigate(tab, ROUND);
      await settle();
      const states = sent.slice(from).filter((m) => m.type === "puzzle").map((m) => [m.state, m.puzzle?.channel_id ?? null]);
      expect(states[0]).toEqual(["loading", null]);
      expect(states.at(-1)).toEqual(["chat", "70"]);
    });
    it("on a site not allowed is remembered for the tab", async () => {
      const url = "https://elsewhere.example/round";
      const tab = await openOn(url, { permit: [ORIGIN + "/*"] });
      await linked(tab, { groupId: 10, name: "Garden", pageUrl: url });
      expect(showing().puzzle.channel_id).toBe("70");
      expect(await press()).toMatchObject({ kind: "relink", linkedTo: "G10", linkedGroup: true, linkedKind: null }); // the key table's name for it
      expect(fake.chrome.storage.session.data.pageTabEntries).toEqual([[tab, { spreadsheetId: null, gid: null, url, target: { huntUid: "h1", groupId: 10 } }]]);
    });
    it("shows the group's chat where its address cannot be read, when opened as a puzzle's page", async () => {
      fake.hideAddress((u) => u.startsWith("https://puzzleboat.com/"));
      const tab = fake.existing(ROUND, { active: true });
      fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: "P2SS", gid: "0", url: ROUND }]];
      await openOn(null, { tab, permit: [ORIGIN + "/*"], table: roundTable({ puzzles: { 2: { url: ROUND } } }) });
      expect(showing().puzzle.channel_id).toBe("70");
    });
    it.each([["a group has", true], ["no group has", false]])("Close solved: a solved puzzle's tab on a page %s is kept: %s", async (_who, kept) => {
      fake.hideAddress((u) => u.startsWith("https://puzzleboat.com/"));
      const tab = fake.existing(ROUND, { active: true });
      const board = fake.existing(`${ORIGIN}/hunts/h1`);
      fake.chrome.storage.session.data.pageTabEntries = [[tab, { spreadsheetId: "P2SS", gid: "0", url: ROUND }]];
      solvedIds.add(2);
      await openOn(null, { tab, permit: [ORIGIN + "/*"], table: (kept ? roundTable : tableWith)({ puzzles: { 2: { url: ROUND } } }) });
      fake.chrome.runtime.onMessage.fire({ action: "closeSolved", payload: {} }, { id: "ext", url: `${ORIGIN}/hunts/h1`, tab: { id: board, windowId: 1, index: 0 } });
      await settle();
      expect(fake.tabs.has(tab)).toBe(kept);
    });
  });
});

describe("background: the Reference sheet and group chats in the panel (1.9)", () => {
  const post = async (sent, msg) => {
    const port = { name: "panel", onMessage: event(), onDisconnect: event(), postMessage: (m) => sent.push(m) };
    fake.chrome.runtime.onConnect.fire(port);
    for (const m of [{ type: "get" }, msg]) {
      port.onMessage.fire({ windowId: 1, ...m });
      await settle();
    }
  };
  it("the header's Reference icon switches to the tab already on it", async () => {
    const ref = fake.existing(rewritten(HUNT_SS, 5));
    fake.existing(rewritten(FILES_SS, 0), { active: true });
    await start();
    await post([], { type: "openLink", kind: "hunt_sheet", url: sheet(HUNT_SS, 5), sheetUrl: null });
    expect(fake.tabs.get(ref).active).toBe(true);
    expect(fake.log.filter(([op]) => op === "create")).toEqual([]);
  });
  it("and opens it beside the tab when none is", async () => {
    fake.existing(rewritten(FILES_SS, 0), { active: true });
    await start();
    await post([], { type: "openLink", kind: "hunt_sheet", url: sheet(HUNT_SS, 5), sheetUrl: null });
    expect([...fake.tabs.values()].filter((t) => t.url === sheet(HUNT_SS, 5) && t.active)).toHaveLength(1);
  });
  it("looking at a group's chat from the list shows it, with its name for mentions and the Reference sheet", async () => {
    huntChannels = [{ channel_id: "70", kind: "group", group_id: 10, puzzle_id: null, name: "Garden (general)", rounds: [], solved: false, unread: 1, last: null }];
    fake.existing(`${ORIGIN}/hunts/h1`, { active: true });
    await start();
    const sent = [];
    await post(sent, { type: "peek", huntUid: "h1", channelId: "70" });
    const snap = lastPuzzle(sent);
    expect(snap.puzzle).toMatchObject({ channel_id: "70", group_chat: true, hunt_sheet_url: sheet(HUNT_SS, 5) });
    expect(snap.channelNames["70"]).toBe("Garden (general)");
  });
});
