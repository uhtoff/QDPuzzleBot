import { gidSwitchUrl, parseSheetUrl, sheetKeyOf } from "./lib/sheetUrl.js";
import { leftAddress, movedAddresses, movedTarget, movedTargetAfterHop, tabsOfPuzzles } from "./lib/movedTab.js";
import { pickLinkTab } from "./lib/linkTabs.js";
import { createRegistry } from "./lib/registry.js";
import { foldDuplicate } from "./lib/foldTab.js";
import { cacheValid, drawerCacheValid, huntCacheValid, stateFor, shouldDeliver } from "./lib/panelState.js";
import { bySheetPath, huntChatPath, huntUnreadPath, parseBoardPuzzleId, parseHuntBoardUrl, puzzleChatPath, wsUrl, WS_TICKET_PATH, removesOrigin, SHEETS_ORIGINS } from "./lib/origin.js";
import { backoffDelay, reconnectVia, resolveAttempt } from "./lib/backoff.js";
import { invalidateOnNavigate, blankTab, pageEntryValid } from "./lib/tabRefresh.js";
import { createLookupGen } from "./lib/lookupGen.js";
import { shouldApplyLookup, canClose, closeVerdict, keylessTable, planWindowClose, keepOneSheetTab, keepsLastTab } from "./lib/closeSolved.js";
import { DEBUG_FLAG, createDebugLog, logUrl } from "./lib/debugLog.js";
import { createPageTabs, pageTabsFor } from "./lib/pageTabs.js";
import { chatNotificationId, notificationId, notifyKind, notifyPrefs, parseNotificationId, solvedChannel } from "./lib/notify.js";
import { createNameCache, resolveName } from "./lib/channelNames.js";
import { notificationText } from "./lib/discordText.js";
import { clockSkew, createMarkers, snowflakeAt } from "./lib/readMarkers.js";
import { applyMessage, badgeCount, badgeText, clearAll, clearChannel, isListed, listHuntName, listRows, nextGraceEnd, peekPuzzle, replayMessages, totals } from "./lib/unreadList.js";
import { validateAction } from "./lib/actions.js";
import { createTabUpdateHandler } from "./lib/tabUpdate.js";
import { panelWindow } from "./lib/panelWindow.js";
import { groupMove } from "./lib/groupMove.js";
import { pickColour, findRoundGroup, findPuzzleGroup } from "./lib/groupColour.js";
import { needsSocket } from "./lib/connection.js";
import { boardReuseTarget, createArrivals, handOverBoardLink } from "./lib/boardReuse.js";
import { createPanelHost } from "./lib/panelHost.js";
import { isWebUrl, buildRequest, classifyPress, createLinkRequests, rememberedPageSheet, linkRequestFits } from "./lib/linkRequest.js";
import { apiGet, apiSend, getOrigin } from "./api.js";
import { PAGE_KEYS_PATH, applyLink, groupPageOf, linkedTo, keyTableUpdate, createKeyRefresher, grantedHuntSite, grantOfferFor, hiddenByHunt, huntOfSheet, huntSiteListed, isSiteGranted, judgeTab, matchPage, overrideNamesSheet, matchedForLog, normalisePageUrl, pressContext, resolvePage, siteOrigin, targetForLookup } from "./lib/pageKeys.js";
import { presenceChannels, createPresenceSender } from "./lib/presence.js";
import { createPageOverrides } from "./lib/pageOverrides.js";

const PANEL_PATH = "src/panel.html";
// Chrome side panel or Firefox sidebar (Firefox cannot open it from the handlers below).
const panelHost = createPanelHost({
  sidePanel: chrome.sidePanel,
  sidebarAction: globalThis.browser?.sidebarAction ?? chrome.sidebarAction,
  action: chrome.action,
  path: PANEL_PATH,
  onAction: (tab) => handleLinkPress(tab, null),
});
// The optional decision log (R-F): off unless chrome.storage.local `debugDecisions` is true. Switch it
// on from the service-worker console: chrome.storage.local.set({debugDecisions: true}).
const debugLog = createDebugLog();
chrome.storage.local.get({ [DEBUG_FLAG]: false }).then((got) => debugLog.set(got?.[DEBUG_FLAG]), () => {});
const linkRequests = createLinkRequests(Date.now); // a press made before its window's panel connected
let registry = createRegistry();
let pageTabs = createPageTabs(); // hunt pages opened by Open puzzle: tabId -> its sheet
const lookupGen = createLookupGen();
const failures = new Map(); // tabId -> "auth" | "error" | "notfound" (transient)
const failedFor = new Map(); // tabId -> {spreadsheetId, gid} the failure was recorded for
const ports = new Map(); // port -> windowId
let socketUp = false;

// ---- unread list state ----
// Read markers persist in chrome.storage.local per dashboard origin. The server answers
// "what is newer than these" per hunt (POST /api/hunts/<uid>/unread); huntCache holds
// that answer, kept current from live events between fetches.
const MARKERS_KEY = "readMarkers";
let markers = createMarkers();
let markersOrigin = null;
let markersVersion = 0; // bumped by mark all / undo: a fetch begun before it is stale
let markersSaveTimer = null;
const huntCache = new Map(); // huntUid -> channels[]
const portHunt = new Map(); // port -> the (unarchived) hunt its panel last showed
const huntTitles = new Map(); // huntUid -> the hunt's name, from its unread fetch
const huntSheetUrls = new Map(); // huntUid -> its Reference sheet's link (or null), from the same fetch
const peeks = new Map(); // port -> {huntUid, channelId}: a chat shown instead of the tab's
const tabAsks = new Map(); // port -> count of "show me my tab" requests, to spot a stale peek
// Channel ids no cached hunt lists (a mini-puzzle's thread, a hunt nobody has open). Each
// is asked about once; a channel that later joins a list is found there, not here.
const misses = new Set();
// The server's clock minus this machine's (ms), from the last unread response. Markers
// and solve times are judged on the server, so "now" for them is nowMs(), not Date.now().
let clockSkewMs = 0;
const nowMs = () => Date.now() + clockSkewMs;
// The dashboard user's Discord id (a string), from the unread response: their own live
// messages are read, as the server already counts them. null until the first fetch.
let selfId = null;
let graceTimer = null; // re-sends the lists when a solved chat's grace window ends
const huntFetches = new Map(); // huntUid -> {again, promise}
const fetchBuffers = new Map(); // huntUid -> live message events seen while its fetch is in flight
const huntFailed = new Map(); // huntUid -> ms of its last failed fetch (e.g. an older dashboard)
const HUNT_RETRY_MS = 60000;
const UNDO_MS = 8000;
let undo = null; // {prev, caches, count, timer} after Mark all read

// The page-key table of the current dashboard (GET /api/page-keys), kept in session storage as
// `pageKeyTable`. `origin` says which dashboard it came from.
let keyTable = { origin: null, hunts: [] };
// "Show its chat here" choices: tabId + page URL -> {huntUid, puzzleId, sheetUrl}, kept in session
// storage as `pageOverrideEntries`. A group's is {huntUid, groupId}.
let overrides = createPageOverrides();
// tabId -> how its granted hunt-site page was resolved (the snapshot's `pageMatch`); absent elsewhere.
const pageMatches = new Map();
// Host-permission origins the extension holds (chrome.permissions.getAll), read in `ready`, on
// every permissions.onAdded / onRemoved, and afresh whenever refreshTab handles a page on a site
// the key table lists (R-D: Firefox may not fire onAdded for a grant made in Options).
let grantedOrigins = [];
// Hunt sites the solver answered "Not now" for: no grant banner for them this session. Kept in
// session storage as `dismissedSites`, and kept across a dashboard origin switch (a site is a site).
let dismissedSites = new Set();
// tabId -> the page URL a press ("Link this page to...") was made on. While the tab stays on that
// page its snapshots offer the grant too, decided here from the current grants and dismissals.
const pressedPages = new Map();
// The current hunt (finding 17): the hunt the solver last selected, in any window, by viewing its board
// (or a puzzle's drawer on it) or by choosing in the picker ("Show its chat here", General, "Make this its
// page"). One for the whole browser: the dashboard is often in one window and the puzzle pages in others.
// It decides a hunt-site page that several hunts hold (several teams' copies, seen by someone holding more
// than one team's role). A sheet or a page opened for a puzzle shows its own chat but selects nothing: the
// hunt is the one whose board was last looked at, which the solver can see. Followed only while the key
// table still lists it (a hunt the solver has lost is not followed, and nothing else stands in for it).
// Kept in local storage as `lastHunt`, so a new window and a restarted browser follow it too.
let lastHunt = null;
function currentHunt() {
  return lastHunt && keyTable.hunts.some((h) => h.uid === lastHunt) ? lastHunt : null;
}

// MV3: the worker is killed when idle; rehydrate the registry before any event.
const ready = (async () => {
  try {
    const { registryEntries } = await chrome.storage.session.get({ registryEntries: [] });
    registry = createRegistry(registryEntries);
    const { pageTabEntries } = await chrome.storage.session.get({ pageTabEntries: [] });
    pageTabs = createPageTabs(pageTabEntries);
    const { pageKeyTable } = await chrome.storage.session.get({ pageKeyTable: null });
    if (pageKeyTable && Array.isArray(pageKeyTable.hunts) && pageKeyTable.origin === (await getOrigin())) keyTable = pageKeyTable;
    else if (pageKeyTable) await chrome.storage.session.set({ pageKeyTable: keyTable }); // another dashboard's table: forget it
  } catch {
    /* start empty */
  }
  try {
    const { pageOverrideEntries } = await chrome.storage.session.get({ pageOverrideEntries: [] });
    overrides = createPageOverrides(pageOverrideEntries);
  } catch {
    /* a malformed stored value: start with no overrides */
  }
  try {
    const { lastHunt: last } = await chrome.storage.local.get({ lastHunt: null });
    if (typeof last === "string") lastHunt = last;
  } catch {
    /* no current hunts */
  }
  try {
    const { dismissedSites: stored } = await chrome.storage.session.get({ dismissedSites: [] });
    if (Array.isArray(stored)) dismissedSites = new Set(stored.filter((x) => typeof x === "string"));
  } catch {
    /* nothing dismissed */
  }
  try {
    const all = await chrome.permissions.getAll();
    grantedOrigins = Array.isArray(all?.origins) ? all.origins : [];
  } catch {
    /* no grants known: every hunt site behaves as 1.4.1 */
  }
  await loadMarkers();
  updateBadge();
  loadKeyTable(); // not awaited: a network call must not stall every handler waiting on `ready`
  // Not awaited: the scan does network lookups and must not stall every handler waiting on `ready`.
  scanOpenTabs();
})();

// storage.session is empty after install/reload/browser restart and restored tabs fire no
// events until visited, so register already-open sheet tabs here. No tab reuse: not new arrivals.
async function scanOpenTabs() {
  const tabs = await chrome.tabs.query({ url: "https://docs.google.com/spreadsheets/*" }).catch(() => []);
  for (const tab of tabs) {
    if (registry.get(tab.id)) continue;
    try {
      await refreshTab(tab);
    } catch {
      /* one bad tab must not stop the scan */
    }
  }
}

const persist = () => {
  schedulePresence(); // every registry change is persisted, so this is also every change of which puzzle a tab is on
  return chrome.storage.session
    .set({ registryEntries: registry.entries(), pageTabEntries: pageTabs.entries(), pageOverrideEntries: overrides.entries(), dismissedSites: [...dismissedSites] })
    .catch(() => {});
};

// Front-tab presence: tell the server which puzzles are the front tab of some window. Function
// declarations (hoisted) and a lazily made sender, because persist() can run during startup rehydrate.
let presenceSender = null;
function presence() {
  presenceSender ??= createPresenceSender({
    send: (msg) => {
      try {
        if (ws && ws.readyState === 1) ws.send(JSON.stringify(msg)); // 1 = open (see lib/connection.js)
      } catch {
        /* a socket that just died: the reconnect sends the full set again */
      }
    },
  });
  return presenceSender;
}
async function currentPresence() {
  await ready;
  const active = await chrome.tabs.query({ active: true });
  return presenceChannels(active.map((t) => t.id), registry);
}
function schedulePresence() {
  return currentPresence()
    .then((c) => presence().update(c))
    .catch(() => {});
}

// The toolbar badge: unread in chats that have a tab open.
function updateBadge() {
  const all = [...huntCache.values()].flat();
  const tracked = registry.entries().map(([, p]) => p.channel_id).filter(Boolean);
  chrome.action.setBadgeText({ text: badgeText(badgeCount(all, tracked)) }).catch(() => {});
}

// What a panel is showing: a peeked chat, else its window's active tab. `tabEntry` is
// the tab's puzzle either way. A non-puzzle tab keeps the hunt the panel last showed.
async function portView(port) {
  const windowId = ports.get(port);
  const [tab] = typeof windowId === "number" ? await chrome.tabs.query({ active: true, windowId }).catch(() => []) : [];
  const tabEntry = tab ? registry.get(tab.id) : undefined;
  const peek = peeks.get(port);
  if (peek) return { huntUid: peek.huntUid, channelId: peek.channelId, tabEntry };
  // A tab that shows no chat lists the current hunt's unread (the board last looked at), else the hunt
  // this panel last showed: not a hunt the solver has since moved on from in another window.
  const huntUid = tabEntry ? (tabEntry.hunt_archived ? null : (tabEntry.hunt_uid ?? null)) : (currentHunt() ?? portHunt.get(port) ?? null);
  return { huntUid, channelId: tabEntry?.channel_id ?? null, tabEntry };
}

// Channels shown in open panels: being read, so not counted.
async function visibleChannels() {
  const out = new Set();
  for (const port of ports.keys()) {
    if (typeof ports.get(port) !== "number") continue;
    const { channelId } = await portView(port);
    if (channelId) out.add(String(channelId));
  }
  return [...out];
}

// The panels' views changed (tab switch, panel closed, tab closed): re-send lists.
async function reconcileUnread() {
  await ready;
  await pushUnread();
}

async function loadMarkers() {
  const origin = await getOrigin();
  const got = await chrome.storage.local.get({ [MARKERS_KEY]: {} }).catch(() => ({}));
  markers = createMarkers(got?.[MARKERS_KEY]?.[origin]);
  markersOrigin = origin;
  // First run: everything already said counts as read.
  if (markers.ensureBaseline(nowMs())) await saveMarkersNow();
}

async function saveMarkersNow() {
  clearTimeout(markersSaveTimer);
  markersSaveTimer = null;
  const origin = markersOrigin;
  if (!origin) return;
  const got = await chrome.storage.local.get({ [MARKERS_KEY]: {} }).catch(() => null);
  if (!got) return;
  const all = { ...(got[MARKERS_KEY] ?? {}), [origin]: markers.stored() };
  await chrome.storage.local.set({ [MARKERS_KEY]: all }).catch(() => {});
}

// Looking at a chat moves its marker on every push: batch the writes.
function saveMarkers() {
  if (!markersSaveTimer) markersSaveTimer = setTimeout(saveMarkersNow, 2000);
}

// Hunts worth keeping a list for: those panels show, and those of open puzzle tabs (badge).
function wantedHunts() {
  const out = new Set(portHunt.values());
  if (currentHunt()) out.add(currentHunt());
  for (const { huntUid } of peeks.values()) out.add(huntUid);
  for (const [, p] of registry.entries()) if (p.hunt_uid && !p.hunt_archived) out.add(p.hunt_uid);
  return out;
}

async function doFetchUnread(uid) {
  fetchBuffers.set(uid, []);
  try {
    return await fetchAndStoreUnread(uid);
  } finally {
    fetchBuffers.delete(uid);
  }
}

async function fetchAndStoreUnread(uid) {
  const version = markersVersion;
  const origin = markersOrigin;
  const known = huntCache.get(uid);
  const sent = Date.now();
  const res = await apiSend(huntUnreadPath(uid), "POST", markers.request(known?.map((c) => c.channel_id)));
  const skew = clockSkew(res?.server_time_ms, sent, Date.now());
  if (origin !== markersOrigin) return "done"; // the dashboard changed meanwhile
  if (version !== markersVersion) return "stale"; // marked all read meanwhile: ask again
  if (!res || res.authRequired || res.error || !Array.isArray(res.channels)) {
    huntCache.delete(uid); // the list hides; nothing else changes
    huntFailed.set(uid, Date.now());
    return "done";
  }
  huntFailed.delete(uid);
  if (typeof res.self_id === "string") selfId = res.self_id;
  if (typeof res.hunt_name === "string") huntTitles.set(uid, res.hunt_name);
  huntSheetUrls.set(uid, res.hunt_sheet_url ?? null);
  if (skew !== null) clockSkewMs = skew;
  // A first-run baseline came from this machine's clock: move it to the server's,
  // then ask again, as this answer was judged against the uncorrected one.
  if (skew !== null && markers.settleBaseline(skew)) {
    markersVersion++;
    await saveMarkersNow();
    return "stale";
  }
  const visible = await visibleChannels();
  // No await from here to the set: messages arriving meanwhile land in the buffer.
  const before = new Map((huntCache.get(uid) ?? []).map((c) => [c.channel_id, c]));
  const now = snowflakeAt(nowMs());
  // The server sends no solve time: a solve sorts from when it was first seen.
  const fresh = res.channels.map((c) => (c.newly_solved ? { ...c, solved_seq: before.get(c.channel_id)?.solved_seq ?? now } : c));
  huntCache.set(uid, replayMessages(fresh, fetchBuffers.get(uid) ?? [], { visible, markers, selfId }));
  for (const c of res.channels) misses.delete(c.channel_id);
  return "done";
}

// Single-flight per hunt; a request made while one is in flight runs once more after it.
function fetchUnread(uid) {
  const inflight = huntFetches.get(uid);
  if (inflight) {
    inflight.again = true;
    return inflight.promise;
  }
  const entry = { again: false, promise: null };
  entry.promise = (async () => {
    let outcome;
    do {
      entry.again = false;
      outcome = await doFetchUnread(uid).catch(() => "done");
    } while (entry.again || outcome === "stale");
    huntFetches.delete(uid);
    await pushUnread();
  })();
  huntFetches.set(uid, entry);
  return entry.promise;
}

const refetchWanted = () => {
  for (const uid of wantedHunts()) fetchUnread(uid);
};

// The tab's own puzzle, for the peek bar's "Back to"; null when not peeking.
function peekInfo(port, view, chans) {
  if (!peeks.has(port)) return null;
  const e = view.tabEntry;
  const own = e?.channel_id ? chans?.find((c) => c.channel_id === e.channel_id) : null;
  return { name: e?.name ?? null, channelId: e?.channel_id ?? null, unread: own?.unread ?? 0 };
}

// Send each panel its list; a chat on screen is read up to now.
async function pushUnread() {
  await ready;
  let moved = false;
  const now = nowMs();
  for (const port of [...ports.keys()]) {
    if (typeof ports.get(port) !== "number") continue;
    const view = await portView(port);
    const uid = view.huntUid;
    let chans = uid ? huntCache.get(uid) : undefined;
    const seen = view.channelId ? chans?.find((c) => c.channel_id === view.channelId) : null;
    if (seen) {
      if (markers.look(seen.channel_id, seen.last?.id, now)) moved = true;
      if (seen.unread || seen.newly_solved) {
        chans = clearChannel(chans, seen.channel_id);
        huntCache.set(uid, chans);
      }
    }
    const rows = chans ? listRows(chans, view.channelId, now) : [];
    safePost(port, {
      type: "unread",
      huntUid: chans ? uid : null,
      huntName: chans ? listHuntName(view.tabEntry?.hunt_uid, uid, huntTitles.get(uid)) : null,
      rows,
      totals: totals(rows),
      undo: undo?.count ?? 0,
      peek: peekInfo(port, view, chans),
    });
  }
  if (moved) saveMarkers();
  updateBadge();
  scheduleGraceEnd(now);
  for (const uid of wantedHunts()) {
    if (huntCache.has(uid) || huntFetches.has(uid)) continue;
    if (Date.now() - (huntFailed.get(uid) ?? 0) < HUNT_RETRY_MS) continue;
    fetchUnread(uid);
  }
}

// Nothing else may happen when a solved chat's grace window closes: push then.
function scheduleGraceEnd(now) {
  clearTimeout(graceTimer);
  graceTimer = null;
  let soonest = null;
  for (const chans of huntCache.values()) {
    const end = nextGraceEnd(chans, now);
    if (end !== null && (soonest === null || end < soonest)) soonest = end;
  }
  if (soonest !== null) graceTimer = setTimeout(pushUnread, Math.max(0, soonest - nowMs()) + 50);
}

function notePortHunt(port, puzzle) {
  if (puzzle?.hunt_uid && !puzzle.hunt_archived) portHunt.set(port, puzzle.hunt_uid);
}

const findChannel = (huntUid, channelId) => huntCache.get(huntUid)?.find((c) => c.channel_id === String(channelId)) ?? null;

// Show another chat in this panel; the browser tab stays put. null = back to the tab.
async function peekChat(port, huntUid, channelId) {
  await ready;
  const windowId = ports.get(port);
  // A restarted background has no list yet (a reconnecting panel re-sends its peek
  // straight away): load it before deciding the chat is gone.
  if (channelId && huntUid && !huntCache.has(huntUid)) {
    const asked = tabAsks.get(port);
    await fetchUnread(huntUid);
    if (tabAsks.get(port) !== asked) return; // a tab switch meanwhile ends the peek
  }
  const ch = channelId ? findChannel(huntUid, channelId) : null;
  const view = await portView(port);
  if (!ch || view.tabEntry?.channel_id === ch.channel_id) {
    peeks.delete(port);
    const [tab] = await chrome.tabs.query({ active: true, windowId }).catch(() => []);
    if (tab) await refreshTab(tab, port);
    else await pushUnread();
    return;
  }
  peeks.set(port, { huntUid, channelId: ch.channel_id });
  warmNames(huntUid);
  const bridgeOn = view.tabEntry?.bridge_enabled !== false;
  safePost(port, {
    type: "puzzle",
    tabId: null,
    puzzle: { ...peekPuzzle(ch, huntUid, huntSheetUrls.get(huntUid)), bridge_enabled: bridgeOn },
    channelNames: namesFor(huntUid, names.cached(huntUid)),
    state: bridgeOn ? "chat" : "unavailable",
    peek: peekInfo(port, view, huntCache.get(huntUid)),
  });
  await pushUnread();
}

// Go to the chat's puzzle: its open tab (this window first), else its sheet in a new
// tab, else (general chat, or no sheet) the hunt board.
async function gotoChat(port, huntUid, channelId) {
  await ready;
  const windowId = ports.get(port);
  if (!findChannel(huntUid, channelId) || typeof windowId !== "number") return;
  peeks.delete(port);
  const tab = await openChannel(huntUid, channelId, windowId);
  if (!tab) return;
  // Already the active tab (no activation event follows): show it now.
  const fresh = await chrome.tabs.get(tab.id).catch(() => null);
  if (fresh && fresh.windowId === windowId) await refreshTab(fresh, port);
}

// Focus the chat's open tab (this window first) and return it; else open its sheet,
// or (general chat, no sheet, or a chat the list does not hold, e.g. a mini) the hunt
// board, in a new tab and return null.
async function openChannel(huntUid, channelId, windowId) {
  const ch = findChannel(huntUid, channelId);
  const board = async () => (await getOrigin()) + "/hunts/" + encodeURIComponent(huntUid);
  if (!ch) {
    await chrome.tabs.create({ url: await board(), windowId, active: true }).catch(() => {});
    return null;
  }
  const tabs = (await Promise.all(registry.tabsForChannel(ch.channel_id).map((id) => chrome.tabs.get(id).catch(() => null)))).filter(Boolean);
  const tab = tabs.find((t) => t.windowId === windowId) ?? tabs[0];
  if (tab) {
    await focusTab(tab);
    return tab;
  }
  const url = ch.kind === "puzzle" && ch.sheet_url ? ch.sheet_url : await board();
  await chrome.tabs.create({ url, windowId, active: true }).catch(() => {});
  return null;
}

function markAllRead() {
  const now = nowMs();
  const prev = markers.markAll(now);
  markersVersion++;
  const caches = new Map(huntCache);
  let count = 0;
  for (const [uid, chans] of huntCache) {
    count += chans.filter((ch) => isListed(ch, now)).length;
    huntCache.set(uid, clearAll(chans));
  }
  clearTimeout(undo?.timer);
  undo = {
    prev,
    caches,
    count,
    timer: setTimeout(() => {
      undo = null;
      pushUnread();
    }, UNDO_MS),
  };
  saveMarkersNow();
  pushUnread();
}

function undoMarkAll() {
  if (!undo) return;
  clearTimeout(undo.timer);
  markers.restore(undo.prev);
  markersVersion++;
  for (const [uid, chans] of undo.caches) huntCache.set(uid, chans);
  undo = null;
  saveMarkersNow();
  pushUnread();
  for (const uid of huntCache.keys()) fetchUnread(uid); // catch up on anything said meanwhile
}

// A board change (a solve, a new puzzle) may change a hunt's list: refetch, debounced.
const boardTimers = new Map();
// Puzzle channel -> ms its solve last notified: one solve is announced in the puzzle's
// own channel and in each meta it feeds, and should notify once.
const solveNotified = new Map();
const SOLVE_DEDUP_MS = 2 * 60000;
function boardChanged(uid) {
  if (!wantedHunts().has(uid) && !huntCache.has(uid)) return;
  clearTimeout(boardTimers.get(uid));
  boardTimers.set(
    uid,
    setTimeout(() => {
      boardTimers.delete(uid);
      fetchUnread(uid);
    }, 1500),
  );
}

const names = createNameCache({
  fetcher: async (huntUid) => {
    const res = await apiGet("/api/hunts/" + encodeURIComponent(huntUid) + "/puzzles");
    if (!Array.isArray(res?.puzzles)) throw new Error("no puzzles");
    return Object.fromEntries(res.puzzles.filter((p) => p.channel_id).map((p) => [String(p.channel_id), p.name]));
  },
});
// Names the puzzle list does not have: a chat a tab shows, or one of a hunt's unread list (a group's chat).
const registryName = (id) => registry.entries().find(([, p]) => p.channel_id === id)?.[1]?.name ?? [...huntCache.values()].flat().find((c) => c.channel_id === id)?.name;
// Bounded wait so a slow dashboard never stalls a notification or snapshot.
const withTimeout = (promise, ms, fallback) => Promise.race([promise, new Promise((r) => setTimeout(() => r(fallback), ms))]);
const huntNames = (huntUid, wantId) => withTimeout(names.ensure(huntUid, wantId), 3000, {});

async function handleMessage(ev) {
  await ready;
  const channelId = ev.channel_id == null ? null : String(ev.channel_id);
  if (!channelId) return;
  const visible = await visibleChannels();
  for (const buf of fetchBuffers.values()) buf.push(ev); // replayed over a refetch's answer
  let known = false;
  for (const [uid, chans] of huntCache) {
    const r = applyMessage(chans, ev, { visible, markers, selfId });
    if (!r.known) continue;
    known = true;
    huntCache.set(uid, r.channels);
  }
  // A chat no cached hunt knows (e.g. a puzzle created a moment ago): ask once.
  if (!known && ev.message?.kind === 0 && !misses.has(channelId)) {
    misses.add(channelId);
    refetchWanted();
  }
  await pushUnread();
  const kind = notifyKind(ev.message);
  if (!kind) return;
  const prefs = notifyPrefs(
    await chrome.storage.sync.get(["notify", "notifyMessages", "notifySolves"]).catch(() => ({})),
  );
  if (kind === "message" && prefs.messages) await notifyMessage(ev, channelId, visible);
  else if (kind === "solve" && prefs.solves) await notifySolve(ev, channelId, visible);
}

// "notifications" is an optional permission: skip silently until/unless granted.
const canNotify = async () =>
  !!chrome.notifications && (await chrome.permissions.contains({ permissions: ["notifications"] }).catch(() => false));

const showNotification = (id, title, message) =>
  chrome.notifications
    .create(id, { type: "basic", iconUrl: chrome.runtime.getURL("icons/icon128.png"), title, message })
    .catch(() => {});

// A person's message: only in a chat with an open tab that no panel shows.
async function notifyMessage(ev, channelId, visible) {
  if (!registry.tabsForChannel(channelId).length || visible.includes(channelId)) return;
  if (!(await canNotify())) return;
  const tabId = registry.tabsForChannel(channelId)[0];
  const huntMap = await huntNames(registry.get(tabId)?.hunt_uid, wantedChannel(ev.message));
  const text = notificationText(ev.message, (id) => resolveName(id, huntMap, registryName));
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab) return;
  showNotification(notificationId(tabId, tab.windowId), registry.get(tabId)?.name ?? "Puzzle chat", text);
}

// A solve: anywhere in a hunt the extension follows (open tabs, the panel's hunt), once
// per puzzle, unless the announcement is on screen in a panel.
async function notifySolve(ev, channelId, visible) {
  const huntUid = [...huntCache].find(([, chans]) => chans.some((c) => c.channel_id === channelId))?.[0];
  const target = solvedChannel(ev.message, channelId);
  if (!huntUid || !target) return;
  const now = Date.now();
  for (const [id, at] of solveNotified) if (now - at > SOLVE_DEDUP_MS) solveNotified.delete(id);
  if (solveNotified.has(target)) return;
  solveNotified.set(target, now);
  if (visible.includes(channelId) || visible.includes(target) || !(await canNotify())) return;
  const huntMap = await huntNames(huntUid, target);
  const name = findChannel(huntUid, target)?.name ?? resolveName(target, huntMap, registryName);
  const text = notificationText(ev.message, (id) => resolveName(id, huntMap, registryName));
  const win = await chrome.windows.getLastFocused().catch(() => null);
  if (typeof win?.id !== "number") return;
  showNotification(chatNotificationId(huntUid, target, win.id), name ? "Solved: " + name : "Puzzle solved", text);
}

// chrome.notifications is undefined until the optional permission is granted, so register
// on startup if present and again when the permission is added.
let notificationClickRegistered = false;
function registerNotificationClick() {
  if (notificationClickRegistered || !chrome.notifications) return;
  notificationClickRegistered = true;
  chrome.notifications.onClicked.addListener(async (id) => {
    const target = parseNotificationId(id);
    if (!target) return;
    // Synchronously, before any await, to stay inside the click's user gesture; Chrome may still reject it.
    panelHost.open(target.windowId);
    chrome.notifications.clear(id);
    if (target.huntUid) {
      await openChannel(target.huntUid, target.channelId, target.windowId);
      return;
    }
    const tab = await chrome.tabs.get(target.tabId).catch(() => null);
    if (!tab) return;
    chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
    chrome.tabs.update(tab.id, { active: true }).catch(() => {});
  });
}
registerNotificationClick();
chrome.permissions.onAdded.addListener(registerNotificationClick);

// One global panel (Chrome side panel / Firefox sidebar) for every tab; non-puzzle
// tabs show "not a puzzle".
function setupPanel() {
  panelHost.setup();
}
setupPanel();

// Content script that lets the dashboard drive the extension. Registered only
// for the configured origin, and only once its host permission is granted.
const DASHBOARD_SCRIPT_ID = "puzzbot-dashboard";
async function registerDashboardScript() {
  const origin = await getOrigin();
  await chrome.scripting.unregisterContentScripts({ ids: [DASHBOARD_SCRIPT_ID] }).catch(() => {}); // may not be registered
  const ok = await chrome.permissions.contains({ origins: [origin + "/*"] }).catch(() => false);
  if (!ok) return;
  await chrome.scripting
    .registerContentScripts([
      { id: DASHBOARD_SCRIPT_ID, matches: [origin + "/*"], js: ["src/dashboard.js"], runAt: "document_start" },
    ])
    .catch(() => {});
}
registerDashboardScript();
chrome.permissions.onAdded.addListener(() => registerDashboardScript());
chrome.permissions.onRemoved.addListener(async (removed) => {
  registerDashboardScript();
  // Access to the current dashboard was revoked: forget everything learned from it.
  if (removesOrigin(removed.origins, await getOrigin())) {
    await resetDashboardState();
  }
});

chrome.runtime.onInstalled.addListener(async (details) => {
  setupPanel();
  createLinkMenu();
  registerDashboardScript();
  if (details.reason !== "install") return;
  const origin = await getOrigin();
  const ok = await chrome.permissions.contains({ origins: [origin + "/*"] }).catch(() => false);
  // Firefox can install without the Sheets permission granted (or it can be revoked later).
  const sheetsOk = await chrome.permissions.contains({ origins: SHEETS_ORIGINS }).catch(() => false);
  if (!ok || !sheetsOk) chrome.runtime.openOptionsPage();
});

// Returns false when a newer lookup for the same tab (or the tab closing) made this one stale.
// `parsed` is the sheet to look up: the tab's own, or (`page`) the remembered sheet of a
// hunt page the extension opened, registered with `page: true` so it is never taken for the sheet.
// The hunt's own spreadsheet on a tab that is no puzzle's answers with its general chat
// (`hunt_sheet: true`, no id or sheet_mode), kept with the parsed spreadsheet and gid.
async function lookup(tabId, parsed, windowId, page = false) {
  const token = lookupGen.begin(tabId);
  if (!parsed) {
    registry.delete(tabId);
    failures.delete(tabId);
    failedFor.delete(tabId);
    persist();
    return true;
  }
  if (cacheValid(registry.get(tabId), parsed, page)) {
    if (registry.setWindow(tabId, windowId)) persist();
    return true;
  }
  // A tab's own lookup asks where a moved sheet went; a hunt page's remembered sheet does not
  // (that tab is not on the sheet, so there is nothing to send on).
  const res = await apiGet(bySheetPath(parsed, { moved: !page }));
  if (!lookupGen.isCurrent(tabId, token)) return false;
  if (!page && res.moved === true) {
    // The sheet has left this address: send the tab on if it is still here. It is not
    // registered: its own update event looks the new address up.
    registry.delete(tabId);
    failures.delete(tabId);
    failedFor.delete(tabId);
    persist();
    const tab = await chrome.tabs.get(tabId).catch(() => null);
    const url = movedTarget({ res, asked: parsed, currentUrl: tab?.url });
    if (url) await chrome.tabs.update(tabId, { url }).catch((e) => console.warn("send on failed", e));
    return true;
  }
  if (res.authRequired) {
    registry.delete(tabId);
    failures.set(tabId, "auth");
    failedFor.set(tabId, parsed);
  } else if (res.error) {
    registry.delete(tabId);
    failures.set(tabId, res.status === 404 ? "notfound" : "error");
    failedFor.set(tabId, parsed);
  } else {
    failures.delete(tabId);
    failedFor.delete(tabId);
    const entry = { ...res.puzzle, bridge_enabled: res.bridge_enabled, spreadsheetId: parsed.spreadsheetId, gid: parsed.gid, windowId };
    registry.set(tabId, page ? { ...entry, page: true } : entry);
  }
  persist();
  return true;
}

// These puzzles' sheets have a new address (a `sheet_moved` push): look their open tabs up
// again, which sends on any still at the old one. Their entries are dropped first, or the
// cached answer would stand.
//
// A tab in a spreadsheet other puzzles share may already have been hopped to a neighbouring
// tab by Sheets itself (lib/movedTab.js), so the OLD address is asked about, taken from the
// tab's entry or from where it was a few seconds ago (leftAddresses), and the tab is sent on
// if it is still in that spreadsheet.
const leftAddresses = new Map(); // tabId -> the puzzle address it last left, same spreadsheet
async function sheetsMoved(puzzleIds) {
  await ready;
  const registered = new Set(tabsOfPuzzles(registry.entries(), puzzleIds));
  const asks = movedAddresses({ entries: registry.entries(), left: leftAddresses, puzzleIds, now: Date.now() });
  for (const [tabId, asked] of asks) {
    leftAddresses.delete(tabId);
    const res = await apiGet(bySheetPath(asked, { moved: true })).catch(() => null);
    const tab = await chrome.tabs.get(tabId).catch(() => null);
    if (!tab) continue;
    if (registered.has(tabId)) registry.delete(tabId);
    const url = movedTargetAfterHop({ res, asked, currentUrl: tab.url });
    if (url) {
      debugLog("moved.follow", { tabId, ...logUrl(url) });
      await chrome.tabs.update(tabId, { url }).catch((e) => console.warn("send on failed", e));
    } else if (registered.has(tabId)) {
      await refreshTab(tab).catch((e) => console.warn("sheet_moved refresh failed", e));
    }
  }
}

// A hunt board on the dashboard shows that hunt's general channel. Same contract as
// lookup(). The entry has no sheet, id or sheet_mode, so the sheet-only paths
// (close solved, files-mode tab reuse) never match it.
async function lookupHunt(tabId, uid, windowId) {
  const token = lookupGen.begin(tabId);
  if (huntCacheValid(registry.get(tabId), uid)) {
    if (registry.setWindow(tabId, windowId)) persist();
    return true;
  }
  const res = await apiGet(huntChatPath(uid));
  if (!lookupGen.isCurrent(tabId, token)) return false;
  registry.delete(tabId);
  failedFor.delete(tabId);
  if (res.authRequired) failures.set(tabId, "auth");
  else if (res.error) failures.set(tabId, res.status === 404 ? "notfound" : "error");
  else {
    failures.delete(tabId);
    registry.set(tabId, { ...res.puzzle, bridge_enabled: res.bridge_enabled, windowId });
  }
  persist();
  return true;
}

// The puzzle whose drawer is open on hunt `uid`'s board. Anything but a clean answer for
// that hunt (an older server without the lookup, a puzzle that's gone) falls back to the
// hunt's general channel, as the board shows without a drawer.
async function lookupDrawer(tabId, id, uid, windowId) {
  const token = lookupGen.begin(tabId);
  if (drawerCacheValid(registry.get(tabId), id, uid)) {
    if (registry.setWindow(tabId, windowId)) persist();
    return true;
  }
  const res = await apiGet(puzzleChatPath(id));
  if (!lookupGen.isCurrent(tabId, token)) return false;
  if (res.authRequired || res.error || !res.puzzle || res.puzzle.hunt_uid !== uid) {
    return lookupHunt(tabId, uid, windowId);
  }
  failures.delete(tabId);
  failedFor.delete(tabId);
  registry.set(tabId, { ...res.puzzle, bridge_enabled: res.bridge_enabled, drawer: id, windowId });
  persist();
  return true;
}

// What a page was resolved to, when it is not a hunt (by link, key match, override or the tab's memory).
// Same contract as lookup(). A puzzle with a sheet is the remembered-page lookup of that sheet; one
// without is looked up by id, its entry valid while `keyed` is that id. A group (`groupId`) is looked up by
// its id (`keyedGroup`): the server answers with its general chat or, when it has none, its target's.
// Only its own chat is taken from the cache: a group just opened gets its chat, or its target, later.
async function lookupTarget(tabId, { puzzleId = null, groupId = null, sheetUrl = null }, windowId) {
  const parsed = !groupId && sheetUrl ? parseSheetUrl(sheetUrl) : null;
  if (parsed) return lookup(tabId, parsed, windowId, true);
  const token = lookupGen.begin(tabId);
  const cached = registry.get(tabId);
  const mine = !!cached && (groupId ? cached.keyedGroup === groupId : cached.keyed === puzzleId);
  if (mine && (!groupId || (cached.group_chat === true && cached.channel_id))) {
    if (registry.setWindow(tabId, windowId)) persist();
    return true;
  }
  const res = await apiGet(groupId ? "/api/groups/" + encodeURIComponent(groupId) + "/chat" : puzzleChatPath(puzzleId));
  if (!lookupGen.isCurrent(tabId, token)) return false;
  if (mine && res.error && !res.authRequired && res.status !== 404) return true; // asked again in vain: keep what it shows
  registry.delete(tabId);
  failedFor.delete(tabId);
  if (res.authRequired) failures.set(tabId, "auth");
  else if (res.error || !res.puzzle) failures.set(tabId, res.status === 404 ? "notfound" : "error");
  else {
    failures.delete(tabId);
    registry.set(tabId, { ...res.puzzle, bridge_enabled: res.bridge_enabled, page: true, ...(groupId ? { keyedGroup: groupId } : { keyed: puzzleId }), windowId });
  }
  persist();
  return true;
}

// Whose chat a remembered tab shows, as a lookupTarget target: the group whose own page it was opened on
// (even for a puzzle with the same link), else the group or sheetless puzzle it was linked to. Null: its sheet.
function rememberedTarget(rem) {
  const group = groupPageOf(keyTable, rem?.url, currentHunt());
  if (group) return { huntUid: group.huntUid, groupId: group.groupId };
  return rem?.target ?? null;
}

// The name of what a remembered tab is linked to, or null when nothing here knows it.
function rememberedName(tabId, rem) {
  const hunts = keyTable.hunts;
  const target = rem.target;
  const rows = target?.groupId ? hunts.flatMap((h) => h.groups || []).filter((g) => g.id === target.groupId)
    : hunts.flatMap((h) => h.puzzles || []).filter((p) => {
      const sheet = parseSheetUrl(p.sheet_url ?? "");
      return target ? p.id === target.puzzleId : !!sheet && sameSheet(sheet, rem);
    });
  const entry = registry.get(tabId);
  return rows.length === 1 ? rows[0].name : entry?.page ? (entry.name ?? null) : null;
}

// The tab shows no puzzle: invalidate any in-flight lookup for its old URL and forget its entry.
function forgetTab(tabId) {
  lookupGen.begin(tabId); // invalidate any in-flight lookup for the old URL
  registry.delete(tabId);
  failures.delete(tabId);
  failedFor.delete(tabId);
  persist();
}

// The URL's origin, or "" when it has none.
function originOf(url) {
  try {
    return new URL(url).origin;
  } catch {
    return "";
  }
}

// First channel mention in a message (content or embeds), to trigger a refetch on a miss.
function wantedChannel(message) {
  const text = [message?.content, ...(message?.embeds ?? []).flatMap((e) => [e?.title, e?.description])].join(" ");
  return /<#(\d+)>/.exec(text)?.[1];
}

const namesFor = (huntUid, huntMap) => ({
  ...Object.fromEntries((huntCache.get(huntUid) ?? []).map((c) => [c.channel_id, c.name])),
  ...Object.fromEntries(registry.entries().filter(([, p]) => p.channel_id).map(([, p]) => [p.channel_id, p.name])),
  ...huntMap,
});

// Fetch (single-flight) off the snapshot path; tell panels when new names land.
function warmNames(huntUid) {
  const before = names.cached(huntUid);
  names.ensure(huntUid).then((map) => {
    if (map === before) return;
    const msg = { type: "names", huntUid, channelNames: namesFor(huntUid, map) };
    for (const [p] of ports) safePost(p, msg);
  });
}

// `tab` is the tab being refreshed: a remembered page tab (the moment `openPage` opened it), or a tab
// still on the page a press was made on, offers the grant (`grantSite`) when its site is an ungranted,
// undismissed hunt site. Chrome withholds an ungranted page's address (`tab.url` empty), so a
// remembered tab's site is read from the URL it was opened with.
async function snapshot(tabId, tab, dashboardPage = false) {
  const puzzle = registry.get(tabId) ?? null;
  const channelNames = namesFor(puzzle?.hunt_uid, names.cached(puzzle?.hunt_uid));
  if (puzzle?.hunt_uid) warmNames(puzzle.hunt_uid);
  return {
    type: "puzzle",
    tabId,
    puzzle,
    channelNames,
    state: stateFor(puzzle ?? undefined, failures.get(tabId), dashboardPage),
    peek: null,
    pageMatch: pageMatches.get(tabId) ?? null,
    grantSite: tab && (pageTabs.get(tabId) || pressedPages.get(tabId) === (tab.url ?? ""))
      ? grantOfferFor(keyTable, tab.url || pageTabs.get(tabId)?.url || "", grantedOrigins, dismissedSites)
      : null,
  };
}

// A window's active tab is a hunt's board (`source`: how refreshTab resolved the tab): that hunt is the
// current hunt now. Showing a page selects nothing: not a sheet or a page opened for a puzzle, not a page
// matched by its address (the same for every team), and not a page with a chat chosen earlier (the choice
// selected its hunt when it was made, in showHere; showing it again must not pull the browser back to it).
const SELECTS_HUNT = new Set(["board", "drawer"]);
function noteWindowHunt(tab, entry, source) {
  const uid = entry?.hunt_uid;
  if (!tab?.active || typeof tab.windowId !== "number" || !uid || entry.hunt_archived) return;
  if (!SELECTS_HUNT.has(source)) return;
  selectHunt(uid, tab.windowId);
}

// Make `uid` the current hunt, and redraw the other windows' panels, which follow it (`fromWindowId`'s own
// tab is being drawn by the caller).
function selectHunt(uid, fromWindowId = null) {
  if (lastHunt === uid) return;
  lastHunt = uid;
  chrome.storage.local.set({ lastHunt }).catch(() => {});
  debugLog("hunt.current", { huntUid: uid });
  refreshPanelTabs(fromWindowId).catch(() => {});
}

// Refresh a tab's state; deliver the snapshot to panels of that tab's window
// when it is the active tab. `only` restricts delivery to one port.
// `redraw`: the tab is only being drawn again (the links or the hunt to follow changed), not looked at
// afresh by the solver, so it selects no hunt. (Two windows on two hunts' boards would otherwise each
// re-select their own and redraw the other, for ever.)
async function refreshTab(tab, only, { redraw = false } = {}) {
  await ready;
  const tabId = tab.id;
  // Before the entry is dropped: the puzzle address this tab is leaving, inside one spreadsheet.
  const leaving = leftAddress(registry.get(tabId), parseSheetUrl(tab.url ?? ""), Date.now());
  if (leaving) leftAddresses.set(tabId, leaving);
  if (invalidateOnNavigate({ tab, registry, failures, failedFor, lookupGen, ports, peeks, post: safePost })) persist();
  const sheet = parseSheetUrl(tab.url ?? "");
  // A hunt page the extension opened shows its puzzle's chat. Its URL is unreadable while it
  // is on the hunt site. A dashboard hunt board shows the hunt's general channel; any
  // other readable non-sheet URL is "not a puzzle".
  const origin = await getOrigin();
  const board = parseHuntBoardUrl(tab.url ?? "", origin);
  // On the current hunt's own site, a page remembered for another hunt's puzzle shows nothing
  // (it is not forgotten: it shows again once its own hunt is current).
  const hunt = currentHunt();
  const rememberedTab = pageTabs.get(tabId);
  const rememberedHidden = !!rememberedTab && hiddenByHunt(keyTable, hunt, rememberedTab.target?.huntUid ?? huntOfSheet(keyTable, rememberedTab.spreadsheetId), rememberedTab.url || tab.url || "");
  // What the tab is remembered for; its chat is its rememberedTarget, else its sheet's.
  const pageSheet = rememberedPageSheet({ remembered: rememberedHidden ? undefined : rememberedTab, isSheet: !!sheet, isBoard: board !== null });
  const huntUid = !sheet && !pageSheet ? board : null;
  // A board with a puzzle's drawer open (?puzzle=) shows that puzzle's chat.
  const drawerId = huntUid ? parseBoardPuzzleId(tab.url ?? "", origin) : null;
  // A page on a granted hunt site shows its own puzzle: its exact stored link, then the override, then the
  // group whose page it is, then key match, then the remembered sheet on its own page (resolvePage). Ungranted sites, and
  // every other URL, take the paths below unchanged.
  const url = tab.url ?? "";
  const onListedSite = !sheet && board === null && originOf(url) !== origin && huntSiteListed(keyTable, url);
  if (onListedSite) {
    // R-D: read the grants afresh (cheap); a failed read keeps what we knew.
    try {
      const all = await chrome.permissions.getAll();
      if (Array.isArray(all?.origins)) grantedOrigins = all.origins;
    } catch {
      /* keep the last known grants */
    }
  }
  const huntSite = onListedSite ? grantedHuntSite(keyTable, url, grantedOrigins) : null;
  if (!huntSite) pageMatches.delete(tabId);
  // For the decision log: how this page was resolved (`kind` is the key-table match's, hunt sites only).
  let how = { source: sheet ? "sheet" : pageSheet ? "page" : "none", kind: null };
  if (huntSite) {
    const remembered = rememberedHidden ? undefined : rememberedTab;
    // Hits in several hunts follow the current hunt.
    const match = matchPage(keyTable, url, { hunt });
    // "Show its chat here" for another hunt's puzzle is kept but not shown, like a remembered page.
    const chosen = overrides.get(tabId, url);
    const override = chosen && hiddenByHunt(keyTable, hunt, chosen.huntUid, url) ? undefined : chosen;
    const { source, target: shown, offerPicker } = resolvePage({ override, match, remembered, url });
    // On a puzzle's exact link an override is dead (the picker offers none there), and left in place it
    // would make Close solved (judgeTab) disagree with the panel: drop it. A link several hunts hold, made
    // single only by the current hunt, does not outrank the override (resolvePage), so it stays.
    if (source === "exact" && override && overrides.delete(tabId, url)) persist();
    // A sheet link several puzzles share is looked up, and its cached entry checked, by the puzzle's id.
    const target = source === "remembered" ? rememberedTarget(remembered) : targetForLookup(keyTable, shown);
    // Another puzzle (or none): blank the panels before the lookup awaits, as a sheet navigation does,
    // so the composer cannot post to the old page's channel meanwhile.
    if (registry.get(tabId) && !pageEntryValid(registry.get(tabId), { target, source, remembered })) {
      blankTab({ tab, registry, failures, failedFor, lookupGen, ports, peeks, post: safePost });
      persist();
    }
    if (target?.general) {
      if (!(await lookupHunt(tabId, target.huntUid, tab.windowId))) return; // superseded
    } else if (target) {
      if (!(await lookupTarget(tabId, target, tab.windowId))) return; // superseded
    } else if (source === "remembered") {
      if (!(await lookup(tabId, remembered, tab.windowId, true))) return; // superseded
    } else forgetTab(tabId);
    pageMatches.set(tabId, { source, url, title: tab.title ?? "", huntUid: target?.huntUid ?? match.huntUid ?? currentHunt(), matched: matchedForLog(match), offerPicker });
    onTabUpdated.pageResolved(tabId); // a new tab duplicating an open puzzle page folds (finding 19b)
    how = { source, kind: match.kind };
  } else if (drawerId !== null) {
    how.source = "drawer";
    if (!(await lookupDrawer(tabId, drawerId, huntUid, tab.windowId))) return; // superseded
  } else if (huntUid) {
    how.source = "board";
    if (!(await lookupHunt(tabId, huntUid, tab.windowId))) return; // superseded
  } else if (!sheet && !pageSheet) {
    forgetTab(tabId);
  } else {
    const target = sheet ? null : rememberedTarget(pageSheet);
    const done = target ? lookupTarget(tabId, target, tab.windowId) : lookup(tabId, sheet ?? pageSheet, tab.windowId, !sheet);
    if (!(await done)) return; // superseded: the newer refresh delivers
  }
  const entry = registry.get(tabId);
  debugLog("match", { ...logUrl(url), source: how.source, kind: how.kind, huntUid: entry?.hunt_uid ?? null, puzzleId: entry?.id ?? null });
  const token = lookupGen.current(tabId);
  const snap = await snapshot(tabId, tab, board === null && !!url && originOf(url) === origin);
  // The captured `tab.active` may be stale after the awaits: ask the browser now.
  const fresh = await chrome.tabs.get(tabId).catch(() => null);
  if (!lookupGen.isCurrent(tabId, token)) return; // a newer lookup began meanwhile
  if (!redraw) noteWindowHunt(fresh, snap.puzzle, how.source);
  for (const [p, windowId] of ports) {
    if ((only && p !== only) || !shouldDeliver(windowId, fresh)) continue;
    if (peeks.has(p)) continue; // showing another chat: Back or a tab switch returns to this one
    notePortHunt(p, snap.puzzle);
    safePost(p, snap);
  }
  reconcileUnread();
}

function safePost(p, msg) {
  try {
    p.postMessage(msg);
  } catch {
    ports.delete(p);
  }
}

function broadcast(msg) {
  for (const p of ports.keys()) safePost(p, msg);
}

// A files-mode puzzle's sheet, a tabs-hunt puzzle's sheet (same spreadsheet AND gid), or the hunt's
// own spreadsheet (Reference, Meta Matching), already open in another tab: switch there and drop the
// duplicate, unless the duplicate is its window's only tab. A hunt-sheet link for another of its sheet
// tabs takes the kept tab there. A tabs-hunt fold is bound to the sheet both tabs show NOW (their live
// URLs): the registry can lag a sheet click inside Sheets.
// `spreadsheetId` is the sheet the fold was queued for: a tab that has since moved to another
// sheet is the user's, and is left alone.
async function maybeReuse(tabId, spreadsheetId) {
  const bail = (reason) => debugLog("fold.bail", { tabId, spreadsheetId, reason });
  const entry = registry.get(tabId);
  if (!entry || entry.spreadsheetId !== spreadsheetId) return bail("the tab has moved to another sheet");
  const tabsMode = entry.sheet_mode === "tabs" && entry.hunt_sheet !== true;
  if (entry.sheet_mode !== "files" && entry.hunt_sheet !== true && !tabsMode) return bail("not a files-mode, tabs-mode or hunt sheet");
  if (tabsMode && (entry.gid === null || entry.gid === undefined)) return bail("a tabs-hunt sheet with no gid");
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab) return bail("the tab is gone");
  // What the fold is bound to: the spreadsheet, or in a tabs hunt the spreadsheet and gid.
  const key = tabsMode ? `${spreadsheetId}#${entry.gid}` : spreadsheetId;
  const keyOf = (url) => (tabsMode ? sheetKeyOf(url ?? "") : parseSheetUrl(url ?? "")?.spreadsheetId);
  if (tabsMode && keyOf(tab.url) !== key) return bail("the tab is on another sheet now");
  const inWindow = await chrome.tabs.query({ windowId: tab.windowId }).catch(() => []);
  const target = registry.reuseTarget(tabId, entry.spreadsheetId, inWindow.length);
  if (target === null) return bail("no other tab to fold into, or the window's only tab");
  const existing = await chrome.tabs.get(target).catch(() => null);
  if (!existing) {
    registry.delete(target);
    persist();
    return bail("the tab to fold into is gone");
  }
  const current = (await moveIntoGroup(tabId, target)) ?? existing;
  const switchTo = entry.hunt_sheet === true ? gidSwitchUrl(tab.url, parseSheetUrl(current.url ?? "")?.gid) : null;
  const folded = await foldDuplicate({
    newTabId: tabId,
    targetId: target,
    key,
    switchTo,
    api: {
      focus: () => focusTab(current),
      // Re-check after the awaits: the target may have been closed, or moved to another
      // sheet, and the new tab may no longer reuse it.
      stillTarget: async (id, k) => {
        if (registry.get(id)?.spreadsheetId !== spreadsheetId) return false;
        const kept = await chrome.tabs.get(id).catch(() => null);
        if (!kept) return false;
        // The registry only learns of a navigation via onUpdated; the live tab may already
        // be elsewhere (or heading there), and closing the duplicate would then lose the page.
        if (keyOf(kept.url) !== k) return false;
        if (kept.pendingUrl && keyOf(kept.pendingUrl) !== k) return false;
        const now = await chrome.tabs.get(tabId).catch(() => null);
        if (!now) return false;
        const count = (await chrome.tabs.query({ windowId: now.windowId }).catch(() => [])).length;
        return registry.reuseTarget(tabId, spreadsheetId, count) === id;
      },
      currentSheet: (id) =>
        chrome.tabs.get(id).then((t) => {
          const ss = keyOf(t.url);
          if (t.pendingUrl && keyOf(t.pendingUrl) !== ss) return undefined;
          return ss;
        }),
      remove: (id) => chrome.tabs.remove(id),
      update: (id, props) => chrome.tabs.update(id, props),
    },
  });
  if (folded) debugLog("fold.folded", { tabId, into: target, reason: "duplicate of an already-open sheet" });
  else bail("a tab moved or closed during the fold");
}

// The duplicate may sit in a tab group (e.g. a restored saved group): the
// existing tab takes its place there, so the group keeps the puzzle.
async function moveIntoGroup(newId, existingId) {
  try {
    const [newTab, existing] = await Promise.all([chrome.tabs.get(newId), chrome.tabs.get(existingId)]);
    const m = groupMove(newTab, existing);
    if (!m) return existing;
    if (m.crossWindow) await chrome.tabs.move(existing.id, { windowId: m.windowId, index: m.index });
    await chrome.tabs.group({ groupId: m.groupId, tabIds: [existing.id] });
    await chrome.tabs.move(existing.id, { index: m.index });
  } catch {
    // Pinned, or the tab/group vanished: dedupe as before.
  }
  // Current state (the move may have changed its window).
  return chrome.tabs.get(existingId).catch(() => null);
}

// Serialised so two duplicates resolving together cannot close each other.
let reuseChain = Promise.resolve();
const queueReuse = (tabId, spreadsheetId) => {
  reuseChain = reuseChain.then(() => maybeReuse(tabId, spreadsheetId)).catch(() => {});
};

async function focusTab(tab) {
  await chrome.tabs.update(tab.id, { active: true }).catch(() => {});
  await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
}

// A board link for a hunt whose board is already open: hand it to that tab, close this one.
// New tabs not yet on a real page (in memory: a worker restart forgets them, so nothing is folded).
const arrivals = createArrivals();
chrome.runtime.onStartup.addListener(() => {
  arrivals.quietUntil(Date.now() + 15000);
  createLinkMenu();
});

async function maybeReuseBoard(tabId) {
  const origin = await getOrigin();
  const tabs = await chrome.tabs.query({}).catch(() => []);
  const newTab = tabs.find((t) => t.id === tabId);
  if (!newTab?.url) return;
  const targetId = boardReuseTarget({ newTab, tabs, origin });
  if (targetId === null || !(await chrome.tabs.get(targetId).catch(() => null))) return;
  await handOverBoardLink({
    targetId,
    newTabId: tabId,
    url: newTab.url,
    api: {
      currentUrl: (id) => chrome.tabs.get(id).then((t) => t.url),
      sendMessage: (id, msg) => chrome.tabs.sendMessage(id, msg),
      update: (id, props) => chrome.tabs.update(id, props),
      focus: (id) => chrome.tabs.get(id).then(focusTab),
      remove: (id) => chrome.tabs.remove(id),
    },
  });
}
const queueBoardReuse = (tabId) => {
  reuseChain = reuseChain.then(() => maybeReuseBoard(tabId)).catch(() => {});
};

// A new tab that duplicates a puzzle page already open in its window (finding 19b): switch to the open
// tab and close the new one. `page` is the normalised URL the fold was queued for: a tab that has since
// moved on is the user's, and is left alone. Only granted hunt-site pages get here (pageFoldKey), never
// the dashboard's origin or a sheet, which fold by their own paths.
async function maybeReusePage(tabId, page) {
  const bail = (reason) => debugLog("fold.bail", { tabId, ...logUrl(page), reason });
  const onPage = (t) => !!t?.url && normalisePageUrl(t.url) === page && (!t.pendingUrl || normalisePageUrl(t.pendingUrl) === page);
  if (originOf(page) === (await getOrigin()) || parseSheetUrl(page)) return bail("not a hunt-site page");
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab) return bail("the tab is gone");
  if (!onPage(tab)) return bail("the tab has moved to another page");
  const inWindow = await chrome.tabs.query({ windowId: tab.windowId }).catch(() => []);
  const existing = inWindow.find((t) => t.id !== tabId && onPage(t));
  if (!existing) return bail("no other tab on this page in its window");
  const folded = await foldDuplicate({
    newTabId: tabId,
    targetId: existing.id,
    key: page, // the fold's binding: here the page's normalised URL
    switchTo: null,
    api: {
      focus: () => focusTab(existing),
      // Re-check after the awaits: the kept tab must still be on the page, in the new tab's window.
      stillTarget: async (id) => {
        const [kept, now] = await Promise.all([chrome.tabs.get(id).catch(() => null), chrome.tabs.get(tabId).catch(() => null)]);
        return onPage(kept) && !!now && kept.windowId === now.windowId;
      },
      currentSheet: (id) => chrome.tabs.get(id).then((t) => (onPage(t) ? page : undefined)),
      remove: (id) => chrome.tabs.remove(id),
      update: (id, props) => chrome.tabs.update(id, props),
    },
  });
  if (folded) debugLog("fold.folded", { tabId, into: existing.id, reason: "duplicate of an already-open puzzle page" });
  else bail("a tab moved or closed during the fold");
}
const queuePageReuse = (tabId, page) => {
  reuseChain = reuseChain.then(() => maybeReusePage(tabId, page)).catch(() => {});
};

// The normalised URL of the page the tab shows, for page folding: a group's own page, or an exact stored link
// or a key (or group) match to one puzzle, on a granted hunt site; else null. A remembered tab (opened or linked
// for a puzzle) is not folded: closing it would lose that record.
function pageFoldKey(tabId) {
  const pm = pageMatches.get(tabId);
  if (!pm || !["exact", "group", "key"].includes(pm.source) || pageTabs.get(tabId)) return null;
  return normalisePageUrl(pm.url) || null;
}

// `registry` is reassigned once `ready` rehydrates it, so hand over a view that reads the
// binding at call time: the object of this moment would never see a lookup land, and no
// sheet tab would be folded.
const onTabUpdated = createTabUpdateHandler({
  arrivals,
  ready,
  registry: { get: (tabId) => registry.get(tabId) },
  refreshTab,
  queueBoardReuse,
  queueReuse,
  pageKey: pageFoldKey,
  queuePageReuse,
  log: debugLog,
});
chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  onTabUpdated(tabId, info, tab);
});
chrome.tabs.onAttached.addListener(async (tabId, { newWindowId }) => {
  await ready;
  if (registry.setWindow(tabId, newWindowId)) persist();
  schedulePresence();
});
chrome.tabs.onDetached?.addListener(() => {
  schedulePresence();
});
chrome.windows.onRemoved?.addListener(() => {
  schedulePresence();
});
chrome.tabs.onCreated.addListener(async (tab) => {
  arrivals.created(tab.id, Date.now());
  await ready;
  if (registry.setWindow(tab.id, tab.windowId)) persist();
});
chrome.tabs.onActivated.addListener(async ({ tabId, windowId }) => {
  // Switching tab ends a peek: the panel follows the tab again. Before any await.
  for (const [p, w] of ports) if (w === windowId) peeks.delete(p);
  await ready;
  if (registry.setWindow(tabId, windowId)) persist();
  schedulePresence();
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (tab) refreshTab(tab);
});
chrome.tabs.onRemoved.addListener(async (tabId) => {
  linkRequests.dropTab(tabId);
  lookupGen.drop(tabId); // synchronous: before any in-flight lookup can resolve
  arrivals.removed(tabId);
  onTabUpdated.removed(tabId);
  leftAddresses.delete(tabId);
  await ready;
  registry.delete(tabId);
  pageTabs.remove(tabId);
  overrides.dropTab(tabId);
  pageMatches.delete(tabId);
  pressedPages.delete(tabId);
  failures.delete(tabId);
  failedFor.delete(tabId);
  persist();
  schedulePresence();
  reconcileUnread();
});
// A prerendered/discarded tab swapped for a new id keeps its page record.
chrome.tabs.onReplaced.addListener(async (addedTabId, removedTabId) => {
  await ready;
  const movedPage = pageTabs.replace(removedTabId, addedTabId);
  const movedOverrides = overrides.replace(removedTabId, addedTabId);
  if (pressedPages.has(removedTabId)) {
    pressedPages.set(addedTabId, pressedPages.get(removedTabId));
    pressedPages.delete(removedTabId);
  }
  if (movedPage || movedOverrides) persist();
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "panel") return;
  ports.set(port, null);
  port.onDisconnect.addListener(() => {
    ports.delete(port);
    portHunt.delete(port);
    peeks.delete(port);
    tabAsks.delete(port);
    reconcileUnread();
  });
  safePost(port, { type: "socket", connected: socketUp });
  port.onMessage.addListener(async (msg) => {
    if (!msg || typeof msg.windowId !== "number") return;
    ports.set(port, msg.windowId);
    if (msg.type === "get") {
      peeks.delete(port); // "show me my tab"
      tabAsks.set(port, (tabAsks.get(port) ?? 0) + 1);
      const [tab] = await chrome.tabs.query({ active: true, windowId: msg.windowId });
      if (tab) await refreshTab(tab, port);
      else reconcileUnread();
      const pendingLink = linkRequests.take(msg.windowId);
      if (pendingLink && linkRequestFits(pendingLink, tab)) safePost(port, { type: "link", ...pendingLink });
    } else if (msg.type === "peek") await peekChat(port, msg.huntUid, msg.channelId ?? null);
    else if (msg.type === "goto") await gotoChat(port, msg.huntUid, msg.channelId);
    else if (msg.type === "openLink") await openLink(msg).catch((e) => console.warn("openLink failed", e));
    else if (msg.type === "hunt") {
      // A reconnecting panel's list: an unloaded background forgot it, and a tab
      // outside any hunt cannot say which hunt that was.
      if (typeof msg.huntUid === "string" && !portHunt.has(port)) portHunt.set(port, msg.huntUid);
    }
    else if (msg.type === "linked") await linkedPage(msg).catch((e) => console.warn("linked failed", e));
    else if (msg.type === "unlinked") await unlinkedPage(msg).catch((e) => console.warn("unlinked failed", e));
    else if (msg.type === "showHere") await showHere(msg).catch((e) => console.warn("showHere failed", e));
    else if (msg.type === "grantDismiss") await grantDismiss(msg.windowId, msg.site);
    else if (msg.type === "markAllRead") markAllRead();
    else if (msg.type === "undoMarkAll") undoMarkAll();
  });
});

// "Show its chat here": the panel chose a puzzle or a group for the page its tab is on, or (`general: true`
// with the hunt's uid) the hunt's general chat. Kept only while the tab is still on that page, and
// only for that page.
async function showHere({ tabId, url, target }) {
  await ready;
  if (typeof tabId !== "number" || typeof url !== "string" || !target || typeof target !== "object") return;
  const general = target.general === true && typeof target.huntUid === "string" && !!target.huntUid;
  if (!general && typeof target.groupId !== "number" && typeof target.puzzleId !== "number" && typeof target.sheetUrl !== "string") return;
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  const page = normalisePageUrl(url);
  if (!tab || !page || normalisePageUrl(tab.url ?? "") !== page) return; // the tab has moved on
  overrides.set(tabId, url, target);
  persist();
  // Choosing in the picker selects the chosen chat's hunt, once, here.
  if (typeof target.huntUid === "string" && target.huntUid) selectHunt(target.huntUid, tab.windowId);
  await refreshTab(tab);
}

// "Not now" on the grant banner: no banner for that site again this session.
async function grantDismiss(windowId, site) {
  await ready;
  if (typeof site !== "string" || !site) return;
  dismissedSites.add(site);
  persist();
  const [tab] = await chrome.tabs.query({ active: true, windowId }).catch(() => []);
  if (tab) await refreshTab(tab);
}

// A host permission was granted or revoked (the panel's banner, Options' Hunt sites, or the
// browser's own settings): re-read what we hold, take a fresh key table after a grant, and redo
// the tab each open panel shows. A revoked site's next refresh is 1.4.1's: no stale key match.
async function onSiteAccessChanged(added) {
  await ready;
  try {
    const all = await chrome.permissions.getAll();
    grantedOrigins = Array.isArray(all?.origins) ? all.origins : [];
  } catch {
    grantedOrigins = [];
  }
  if (added) await loadKeyTable({ refreshPanels: false }); // redone just below, whatever the table
  await refreshPanelTabs();
}

// Redo the active tab of each window that has a panel open.
async function refreshPanelTabs(exceptWindowId = null) {
  const windows = new Set([...ports.values()].filter((w) => typeof w === "number" && w !== exceptWindowId));
  for (const windowId of windows) {
    const [tab] = await chrome.tabs.query({ active: true, windowId }).catch(() => []);
    if (tab) await refreshTab(tab, undefined, { redraw: true }).catch(() => {});
  }
}
// Host access only: a notifications grant changes nothing here.
chrome.permissions.onAdded.addListener((p) => p?.origins?.length && onSiteAccessChanged(true));
chrome.permissions.onRemoved.addListener((p) => p?.origins?.length && onSiteAccessChanged(false));

// ---- dashboard actions (from src/dashboard.js) ----

async function workOn(url, senderTab) {
  const parsed = parseSheetUrl(url);
  const tabId = registry.findFilesTab(parsed.spreadsheetId);
  const existing = tabId === null ? null : await chrome.tabs.get(tabId).catch(() => null);
  if (existing) return focusTab(existing); // stays where it is; its own window is focused
  await chrome.tabs.create({ url, windowId: senderTab.windowId, active: true });
}

// Tab already showing this exact sheet link (same file, and same gid when given).
function sameSheet(a, b) {
  return a.spreadsheetId === b.spreadsheetId && (a.gid ?? null) === (b.gid ?? null);
}

// Serialised so quick clicks cannot pick the same colour or lose a groupColours write.
let groupChain = Promise.resolve();
const queueOpen = (open) => {
  groupChain = groupChain.then(open).catch(() => {});
  return groupChain;
};

// Open (or reuse) each URL as a background tab in the sender's window.
// `onPageTab(tabId, url)` is told about each non-sheet (puzzle page) tab created.
async function openTabs(urls, windowId, onPageTab) {
  const open = await chrome.tabs.query({ url: "https://docs.google.com/spreadsheets/*" }).catch(() => []);
  const tabIds = [];
  for (const url of urls) {
    const want = parseSheetUrl(url);
    if (!want) {
      // A non-sheet page (the puzzle page). Without host permission its open
      // tabs' URLs are unreadable, so always create it rather than try to reuse.
      const created = await chrome.tabs.create({ url, windowId, active: false }).catch(() => null);
      if (created) {
        tabIds.push(created.id);
        onPageTab?.(created.id, url);
      }
      continue;
    }
    // Files mode: the spreadsheet identifies the puzzle (Sheets rewrites #gid, so don't compare it).
    const regId = registry.findFilesTab(want.spreadsheetId);
    const regTab = regId !== null && !tabIds.includes(regId) ? await chrome.tabs.get(regId).catch(() => null) : null;
    const have =
      regTab ??
      open.find((t) => {
        const p = parseSheetUrl(t.url ?? "");
        return p && sameSheet(p, want) && !tabIds.includes(t.id);
      });
    if (have) {
      if (have.windowId !== windowId) await chrome.tabs.move(have.id, { windowId, index: -1 }).catch(() => {});
      tabIds.push(have.id);
    } else {
      const created = await chrome.tabs.create({ url, windowId, active: false }).catch(() => null);
      if (created) tabIds.push(created.id);
    }
  }
  return tabIds;
}

// `reuse`: add to an open group with this title (rounds). Puzzles pass false: their group
// was already looked for by identity (findPuzzleGroup), so a same-named group is someone else's.
async function groupTabs(name, tabIds, windowId, reuse = true) {
  if (!tabIds.length) return;
  const key = name.trim().toLowerCase();
  const readStored = async () => (await chrome.storage.local.get("groupColours").catch(() => ({}))).groupColours ?? {};
  const remember = async (colour) => {
    const latest = await readStored();
    await chrome.storage.local.set({ groupColours: { ...latest, [key]: colour } }).catch(() => {});
  };
  const stored = await readStored();
  const groups = await chrome.tabGroups.query({ windowId }).catch(() => []);
  const existingGroup = reuse ? findRoundGroup(name, groups) : null;
  // On any failure (pinned tab, vanished group) the tabs stay open, ungrouped.
  try {
    if (existingGroup) {
      // Reuse the open group; leave its colour alone (record it if not yet remembered).
      await chrome.tabs.group({ groupId: existingGroup.id, tabIds });
      if (!stored[key]) await remember(existingGroup.color);
      return;
    }
    const colour = pickColour(name, groups.map((g) => g.color), stored[key]);
    const groupId = await chrome.tabs.group({ tabIds, createProperties: { windowId } });
    await chrome.tabGroups.update(groupId, { title: name, color: colour });
    await remember(colour);
  } catch {
    // leave the tabs ungrouped
  }
}

async function openRound(name, urls, senderTab) {
  const tabIds = await openTabs(urls, senderTab.windowId);
  await groupTabs(name, tabIds, senderTab.windowId);
}

// An individual puzzle: its sheet plus the puzzle page from the hunt, in a
// group named after the puzzle. A second click focuses that puzzle's own group
// (one holding its remembered page; a round's group holds its meta's sheet too)
// instead of creating duplicate tabs.
async function openPuzzle(name, urls, senderTab) {
  const windowId = senderTab.windowId;
  const want = parseSheetUrl(urls[0]); // validated sheet URL
  const groups = await chrome.tabGroups.query({ windowId }).catch(() => []);
  // Only same-named groups can be this puzzle's; learn which puzzles their tabs hold.
  const tabsOf = new Map();
  for (const g of groups) {
    if (!findRoundGroup(name, [g])) continue;
    const tabs = await chrome.tabs.query({ groupId: g.id }).catch(() => []);
    tabsOf.set(
      g.id,
      tabs.map((t) => {
        const pageSheet = pageTabs.get(t.id);
        return pageSheet ? { ...pageSheet, page: true } : { ...registry.get(t.id), page: false };
      }),
    );
  }
  const existing = findPuzzleGroup(name, groups, tabsOf, want);
  if (existing) {
    const tabs = await chrome.tabs.query({ groupId: existing.id }).catch(() => []);
    if (tabs[0]) await focusTab(tabs[0]);
    return;
  }
  // Remember the page against its sheet so its chat shows and Close solved can close it.
  const tabIds = await openTabs(urls, windowId, (id, url) => {
    if (want) pageTabs.add(id, want, url);
    persist();
  });
  await groupTabs(name, tabIds, windowId, false);
}

// The dashboard's "Puzzle page" link, routed through the extension: open the page as a
// normal click would (active, beside the dashboard tab) and remember it against its sheet,
// so its chat shows in the panel and Close solved can close it.
// A tab in the sender's window already on that page (same normalised URL) is switched to instead,
// remembered if it is not yet, and refreshed. Only a readable address can match: on an ungranted
// site the browser hides it, so a new tab opens as before.
async function openPage(sheetUrl, puzzleUrl, senderTab) {
  const sheet = parseSheetUrl(sheetUrl);
  // A group's page (from its chat's header) comes with no sheet: the tab is remembered for the group.
  const held = sheet ? null : groupPageOf(keyTable, puzzleUrl, currentHunt());
  const group = held && { huntUid: held.huntUid, groupId: held.groupId };
  const page = normalisePageUrl(puzzleUrl);
  const samePage = (u) => !!u && normalisePageUrl(u) === page;
  const inWindow = page ? await chrome.tabs.query({ windowId: senderTab.windowId }).catch(() => []) : [];
  const open = inWindow.find((t) => t.id !== senderTab.id && samePage(t.url) && (!t.pendingUrl || samePage(t.pendingUrl)));
  // Switch to it; if it closed or moved on meanwhile, open the page in a new tab as usual.
  const now = open ? await chrome.tabs.update(open.id, { active: true }).catch(() => null) : null;
  if (now && (now.url === undefined || samePage(now.url)) && (!now.pendingUrl || samePage(now.pendingUrl))) {
    // Remember it for the clicked puzzle; one remembered for another (another hunt's copy) is re-pointed,
    // and an override on this page dropped, so the clicked puzzle shows. Any override on this page that
    // names another puzzle (or General) is dropped too, remembered or not.
    const had = pageTabs.get(open.id);
    if (sheet && (!had || had.spreadsheetId !== sheet.spreadsheetId || (had.gid ?? null) !== (sheet.gid ?? null))) {
      pageTabs.add(open.id, sheet, puzzleUrl);
      if (had) overrides.delete(open.id, open.url);
      persist();
    }
    if (!sheet && !had && group) {
      pageTabs.add(open.id, null, puzzleUrl, group);
      persist();
    }
    const override = overrides.get(open.id, open.url);
    if (sheet && override && !overrideNamesSheet(keyTable, override, sheet) && overrides.delete(open.id, open.url)) persist();
    debugLog("open.reuse", { tabId: open.id, ...logUrl(puzzleUrl) });
    const fresh = await chrome.tabs.get(open.id).catch(() => null);
    if (fresh) refreshTab(fresh).catch(() => {});
    return;
  }
  const created = await chrome.tabs
    .create({ url: puzzleUrl, windowId: senderTab.windowId, index: senderTab.index + 1, openerTabId: senderTab.id, active: true })
    .catch(() => null);
  if (!created || (!sheet && !group)) return;
  pageTabs.add(created.id, sheet, puzzleUrl, group);
  persist();
  refreshTab(created).catch(() => {});
}

// A panel header link (sheet, Discord, puzzle page, Reference sheet): reuse a tab already on it, as the
// dashboard's page link does, else open it next to the panel window's tab.
async function openLink({ windowId, kind, url, sheetUrl }) {
  if (typeof url !== "string" || !/^https?:\/\//i.test(url) || !["sheet", "discord", "page", "hunt_sheet"].includes(kind)) return;
  const [active] = await chrome.tabs.query({ active: true, windowId });
  if (!active) return;
  if (kind === "page") {
    const page = normalisePageUrl(url);
    if (page && active.url && normalisePageUrl(active.url) === page) return;
    await openPage(typeof sheetUrl === "string" ? sheetUrl : null, url, active);
    return;
  }
  // Discord tabs' urls are readable only once the panel has been granted discord.com.
  const tabs = await chrome.tabs.query(kind === "discord" ? { url: "https://discord.com/*" } : { url: "https://docs.google.com/spreadsheets/*" }).catch(() => []);
  const pick = pickLinkTab(kind, url, tabs, active);
  debugLog("link.open", { kind, action: pick.action });
  if (pick.action === "stay") return;
  if (pick.action === "focus") return focusTab(pick.tab);
  if (pick.action === "navigate") {
    await chrome.tabs.update(pick.tab.id, { url }).catch(() => {});
    return focusTab(pick.tab);
  }
  await chrome.tabs.create({ url, windowId, index: active.index + 1, openerTabId: active.id, active: true }).catch(() => {});
}

// ---- "Link this page to..." (toolbar press, shortcut, right-click) ----

// Chrome/Firefox create the menu on install; the click listener is registered at top level.
function createLinkMenu() {
  if (!chrome.contextMenus?.create) return;
  chrome.contextMenus.remove?.("link-page", () => {
    void chrome.runtime.lastError; // absent on first install
    chrome.contextMenus.create({ id: "link-page", title: "Link this page to\u2026", contexts: ["page", "link"] }, () => {
      void chrome.runtime.lastError; // duplicate id: already there
    });
  });
}

// Hand the tab (or a right-clicked link) to the window's panel. The panel was already opened
// from the gesture, synchronously, before this runs.
async function handleLinkPress(tab, info) {
  if (!tab || typeof tab.windowId !== "number") return;
  try {
    await ready;
    const origin = await getOrigin();
    const url = tab.url ?? "";
    const hunt = currentHunt();
    const rem = pageTabs.get(tab.id);
    // Remembered for this same page (one remembered with no address counts on any: resolvePage).
    const remHere = !!rem && (!rem.url || normalisePageUrl(rem.url) === normalisePageUrl(url));
    const stored = linkedTo(keyTable, url, hunt);
    const kind = classifyPress({
      url,
      isSheet: !!parseSheetUrl(url),
      isBoard: parseHuntBoardUrl(url, origin) !== null,
      isDashboard: originOf(url) === origin,
      linked: !!stored || remHere,
      linkUrl: info?.linkUrl ?? null,
      linkIsSheet: !!(info?.linkUrl && parseSheetUrl(info.linkUrl)),
      linkIsBoard: !!(info?.linkUrl && parseHuntBoardUrl(info.linkUrl, origin) !== null),
      linkIsDashboard: !!(info?.linkUrl && originOf(info.linkUrl) === origin),
    });
    if (kind === "none") return;
    pressedPages.set(tab.id, url);
    // The picker's hunt hint: the current hunt (the board last looked at, or a chat chosen in the picker), else the
    // hunt its panel last showed.
    let hintUid = hunt;
    for (const [p, windowId] of ports) {
      if (hintUid === null && windowId === tab.windowId && portHunt.has(p)) hintUid = portHunt.get(p);
    }
    const linkedGroup = (stored ?? rem?.target)?.groupId ?? null;
    const linkedKind = linkedGroup === null ? null : keyTable.hunts.flatMap((h) => h.groups || []).find((g) => g.id === linkedGroup)?.kind ?? null;
    const req = { ...buildRequest({ kind, tab, info, hintUid }), ...pressContext(keyTable, url, grantedOrigins, dismissedSites, info?.linkUrl ?? null, hunt), ...(kind === "relink" ? { linkedTo: stored?.name ?? rememberedName(tab.id, rem), linkedGroup: linkedGroup !== null, linkedKind } : {}) };
    let delivered = false;
    for (const [p, windowId] of ports) {
      if (windowId !== tab.windowId) continue;
      safePost(p, { type: "link", ...req });
      delivered = true;
    }
    if (!delivered) linkRequests.put(tab.windowId, req);
    // On a site not allowed the page shows nothing by itself: remember the tab for what it is linked to, as
    // the dashboard's Puzzle page link does, so the chat shows.
    if (kind === "relink" && stored && !remHere && !grantedHuntSite(keyTable, url, grantedOrigins)) {
      const sheet = stored.sheetUrl ? parseSheetUrl(stored.sheetUrl) : null;
      pageTabs.add(tab.id, sheet, url, linkTarget(stored, sheet));
      persist();
      refreshTab(tab).catch(() => {});
    }
  } catch (e) {
    console.warn("link press failed", e);
  }
}

if (chrome.commands?.onCommand) {
  chrome.commands.onCommand.addListener((command, tab) => {
    if (command !== "link-page" || !tab) return;
    panelHost.openFromGesture(tab.windowId); // before any await: the user gesture
    handleLinkPress(tab, null);
  });
}
if (chrome.contextMenus?.onClicked) {
  chrome.contextMenus.onClicked.addListener((info, tab) => {
    if (info.menuItemId !== "link-page" || !tab) return;
    panelHost.openFromGesture(tab.windowId); // before any await: the user gesture
    handleLinkPress(tab, info);
  });
}

// Write a link the panel just saved (or removed: `url` "") into the key table, so what it shows follows at
// once. Any load already under way was asked for before the save and is dropped; the next one that
// arrives replaces this (linkedPage and unlinkedPage start one).
function noteLink(msg, url) {
  if (typeof msg.puzzleId !== "number" && typeof msg.groupId !== "number") return;
  keyGen++;
  keyTable = applyLink(keyTable, { ...msg, puzzleId: msg.puzzleId ?? null, groupId: msg.groupId ?? null, url });
  chrome.storage.session.set({ pageKeyTable: keyTable }).catch(() => {});
}

// What the panel linked, for the tab's record: only what has no sheet needs one.
function linkTarget(msg, sheet) {
  if (sheet || typeof msg.huntUid !== "string") return null;
  if (typeof msg.groupId === "number") return { huntUid: msg.huntUid, groupId: msg.groupId };
  return typeof msg.puzzleId === "number" ? { huntUid: msg.huntUid, puzzleId: msg.puzzleId } : null;
}

// The panel linked a page to a puzzle or a group: show it at once (noteLink), remember the tab for it, and
// open the link beside it when it was a right-clicked link. Then only the opened tab
// is remembered: the page the link was on is another page, never this puzzle's to close.
async function linkedPage(msg) {
  const { tabId, windowId } = msg;
  if (typeof tabId !== "number") return;
  const page = isWebUrl(msg.openUrl) ? msg.openUrl : typeof msg.pageUrl === "string" ? msg.pageUrl : "";
  if (page) noteLink(msg, page);
  // Linking is a choice made in the picker: its hunt is the one the solver is working in.
  if (typeof msg.huntUid === "string" && msg.huntUid) {
    const linkedTab = await chrome.tabs.get(tabId).catch(() => null);
    selectHunt(msg.huntUid, linkedTab?.windowId ?? windowId ?? null);
  }
  const sheet = typeof msg.sheetUrl === "string" ? parseSheetUrl(msg.sheetUrl) : null;
  const target = linkTarget(msg, sheet);
  let activeTab = null;
  if (isWebUrl(msg.openUrl)) {
    const source = await chrome.tabs.get(tabId).catch(() => null);
    const created = await chrome.tabs
      .create({
        url: msg.openUrl,
        windowId: source?.windowId ?? windowId,
        ...(source ? { index: source.index + 1 } : {}),
        openerTabId: tabId,
        active: true,
      })
      .catch(() => null);
    if (created) {
      if (sheet || target) pageTabs.add(created.id, sheet, msg.openUrl, target);
      activeTab = created;
    }
  }
  if (!isWebUrl(msg.openUrl)) {
    if (sheet || target) pageTabs.add(tabId, sheet, typeof msg.pageUrl === "string" ? msg.pageUrl : null, target);
    else pageTabs.remove(tabId);
    // A chat chosen for this page before gives way to what it was just linked to. Not where a group holds
    // the page and a puzzle was linked: the link changes nothing that page shows.
    if (typeof msg.groupId === "number" || !groupPageOf(keyTable, page, msg.huntUid ?? null)) overrides.delete(tabId, page);
  }
  persist();
  if (!activeTab) activeTab = await chrome.tabs.get(tabId).catch(() => null);
  if (activeTab) refreshTab(activeTab).catch(() => {});
  await loadKeyTable({ refreshPanels: false });
  await refreshPanelTabs(); // every window's: another may show the same page
}

// The panel removed a puzzle's or group's link ("This isn't its page"): the tab is no longer remembered as its
// page, and the links are read afresh so the page re-matches at once.
async function unlinkedPage(msg) {
  const { tabId } = msg;
  const sheet = typeof msg.sheetUrl === "string" ? parseSheetUrl(msg.sheetUrl) : null;
  const had = typeof tabId === "number" ? pageTabs.get(tabId) : null;
  const gone = linkTarget(msg, null);
  const isGone = (t) => !!t && !!gone && (gone.groupId ? t.groupId === gone.groupId : t.puzzleId === gone.puzzleId);
  noteLink(msg, "");
  if (had && ((sheet && sameSheet(had, sheet)) || isGone(had.target))) {
    pageTabs.remove(tabId);
    persist();
  }
  await loadKeyTable({ refreshPanels: false });
  await refreshPanelTabs();
  const tab = typeof tabId === "number" ? await chrome.tabs.get(tabId).catch(() => null) : null;
  if (tab) await refreshTab(tab).catch(() => {});
}

// Re-ask the server about every registered tab (cached solved flags go stale)
// and close those whose puzzle is now solved, plus any hunt page Open puzzle
// opened for a solved puzzle (looked up even if its sheet tab is gone).
// On a granted hunt site, after a fresh key table, it also closes pages the extension
// never opened that are exactly a solved puzzle's stored link or name it through an id key,
// and keeps a remembered page that has moved on to another puzzle's page. A window is never left empty.
// `pressedHunt`: the hunt whose board the button was pressed on. Only that hunt's solved puzzles close
// anything: their sheets, the pages opened or linked for them, and any hunt-site page that is theirs by
// its address (another team's copy of a puzzle is not this press's, solved or not).
async function closeSolved(pressedHunt = null) {
  // Refetch the key table first (one request): a stale table never decides. When the refetch
  // fails or is superseded, no key decides anything: a remembered page on a granted site closes
  // only on the URL it was opened with (or where "Show its chat here" names its puzzle, the solver's
  // own choice, not a key), and no page the extension never opened closes.
  // Its own refetch redoes no panel mid-flow (no lookups racing the closing); a changed table
  // redoes them once the closing is done.
  const versionBefore = keyTableVersion;
  const fresh = await loadKeyTable({ refreshPanels: false });
  debugLog("close.table", { fresh: !!fresh, hunts: keyTable.hunts.length });
  const table = fresh ? keyTable : { hunts: [] };
  const judgeTable = fresh ? keyTable : keylessTable(keyTable);
  const origin = await getOrigin();
  // The dashboard's own origin is never a hunt site: its pages never close as hunt pages.
  // `hunt` decides a page several hunts hold: the pressed hunt for a page the extension never opened, the
  // remembered puzzle's own hunt for a page it did.
  const judgeIn = (hunt) => (t) =>
    judgeTab(t, { table: judgeTable, origins: grantedOrigins, override: overrides.get(t.id, t.url ?? ""), dashboardOrigin: origin, hunt });
  const puzzleHunt = new Map(table.hunts.flatMap((h) => (h.puzzles || []).map((p) => [p.id, h.uid])));
  const judgeFor = (item) => judgeIn(item?.kind === "keyed" ? pressedHunt : (puzzleHunt.get(item?.puzzleId) ?? null));
  // Each solved puzzle's stored link, in the pressed hunt: a page the extension never opened closes on
  // exactly that, or on an id key.
  const solvedInTable = new Map(
    table.hunts.filter((h) => !pressedHunt || h.uid === pressedHunt).flatMap((h) => (h.puzzles || []).filter((p) => p.solved).map((p) => [p.id, p.url ?? ""])),
  );
  // Every puzzle's stored link, from the fresh table only (none after a failed refetch).
  const storedUrls = new Map(table.hunts.flatMap((h) => (h.puzzles || []).map((p) => [p.id, p.url ?? ""])));
  // {kind: "keyed", tabId, puzzleId, storedUrl, remembered, rememberedUrl, moved}: every granted-site
  // page judged by the address it shows now, remembered tabs (`remembered`) included: a tab opened or
  // linked for one puzzle may be showing a page that is another's (it `moved` off `rememberedUrl`, or the
  // page is also the pressed hunt's puzzle's link).
  const keyed = [];
  const movedOn = (rem, url) => !!rem?.url && normalisePageUrl(rem.url) !== normalisePageUrl(url);
  const sites = new Set(table.hunts.flatMap((h) => h.sites || []));
  const seen = new Set();
  for (const site of sites) {
    if (!isSiteGranted(site, grantedOrigins)) continue;
    for (const t of await chrome.tabs.query({ url: siteOrigin(site) }).catch(() => [])) {
      const rem = pageTabs.get(t.id);
      if (seen.has(t.id) || !t.url || parseSheetUrl(t.url) || originOf(t.url) === origin) continue;
      seen.add(t.id);
      const g = judgeIn(pressedHunt)(t);
      const puzzleId = g?.puzzleId ?? null;
      if (puzzleId === null || !solvedInTable.has(puzzleId)) continue;
      const storedUrl = solvedInTable.get(puzzleId);
      // Exactly on its stored link, or on another page of it through an id key (finding 16, no override),
      // or one whose "Show its chat here" names it (General names no puzzle, so never gets here).
      const onStored = !!storedUrl && normalisePageUrl(t.url) === normalisePageUrl(storedUrl);
      if (onStored || g.override || g.idKey) keyed.push({ kind: "keyed", tabId: t.id, puzzleId, storedUrl, remembered: !!rem, rememberedUrl: rem?.url ?? null, moved: movedOn(rem, t.url) });
    }
  }
  // Files-mode sheets, and tabs-mode puzzle sheets (by gid: the sheet the tab shows); page tabs close
  // through the page pass below. A board's drawer entry (`drawer`) is a dashboard tab, never a sheet to close.
  const otherHunt = (uid) => !!pressedHunt && !!uid && uid !== pressedHunt;
  const tabsSheet = (e) => e.sheet_mode === "tabs" && e.hunt_sheet !== true && e.gid !== null && e.gid !== undefined;
  const entries = registry.entries().filter(([, e]) => (e.sheet_mode === "files" || tabsSheet(e)) && !e.page && !e.drawer && !otherHunt(e.hunt_uid));
  const sheetLookups = entries.map(async ([tabId, entry]) => ({
    kind: "sheet",
    tabId,
    entry,
    res: await apiGet(bySheetPath({ spreadsheetId: entry.spreadsheetId, gid: entry.gid ?? null })),
  }));
  const pageLookups = pageTabs.sheets().map(async (sheet) => ({
    kind: "page",
    sheet,
    res: await apiGet(bySheetPath(sheet)),
  }));
  const results = await Promise.allSettled([...sheetLookups, ...pageLookups]);
  const solved = []; // {kind, tabId, spreadsheetId}
  for (const r of results) {
    if (r.status !== "fulfilled") continue;
    const { kind, res } = r.value;
    if (res.authRequired || res.error || !res.puzzle) continue;
    if (otherHunt(res.puzzle.hunt_uid)) continue; // another hunt's puzzle: not this press's
    if (kind === "page") {
      // Page lookups never touch the registry: the page is not a sheet tab.
      if (!res.puzzle.solved) continue;
      const { spreadsheetId, gid } = r.value.sheet;
      for (const tabId of pageTabsFor(pageTabs.entries(), spreadsheetId, gid)) {
        if (groupPageOf(keyTable, pageTabs.get(tabId)?.url, res.puzzle.hunt_uid)) continue; // a group's page: never a puzzle's to close
        solved.push({ kind, tabId, spreadsheetId, puzzleId: res.puzzle.id, openedUrl: pageTabs.get(tabId)?.url ?? null, storedUrl: storedUrls.get(res.puzzle.id) ?? "" });
      }
      continue;
    }
    const { tabId, entry } = r.value;
    // The tab may have closed or moved on while we waited: never re-insert it.
    const current = registry.get(tabId);
    if (!shouldApplyLookup(current, entry.spreadsheetId, tabsSheet(entry) ? entry.gid : undefined)) continue;
    registry.set(tabId, { ...current, ...res.puzzle, bridge_enabled: res.bridge_enabled });
    // A tabs-mode sheet carries its gid: it closes only while the tab is still on that sheet.
    if (res.puzzle.solved) solved.push({ kind, tabId, spreadsheetId: entry.spreadsheetId, ...(tabsSheet(entry) ? { gid: entry.gid, onSolvedSheet: res.puzzle.on_solved_sheet === true } : {}) });
  }
  // A keyed tab remembered or re-linked meanwhile (while we waited) is judged as a remembered page.
  // Otherwise it stands for its tab where the tab has no item of its own, or has moved on: a moved-on
  // tab's own puzzle cannot close it on another puzzle's page.
  for (const k of keyed) {
    const now = pageTabs.get(k.tabId);
    if (!!now !== k.remembered || (now && (now.url ?? null) !== k.rememberedUrl)) continue;
    const at = solved.findIndex((s) => s.tabId === k.tabId);
    if (at === -1) solved.push(k);
    else if (k.moved) solved[at] = k;
  }
  persist();
  // Any page on the dashboard's own origin (a board or not) is kept, remembered tabs included.
  const isDashboardUrl = (u) => originOf(u) === origin;
  const itemFor = (tabId) => solved.find((s) => s.tabId === tabId);
  // `log`: the first pass writes each item's verdict to the decision log; the re-checks do not.
  const stillSolved = async (list, log = false) =>
    (
      await Promise.all(
        list.map(async (s) => {
          const tab = await chrome.tabs.get(s.tabId).catch(() => null);
          const v = closeVerdict(s, tab, isDashboardUrl, judgeFor(s));
          if (log) debugLog("close.item", { kind: s.kind, tabId: s.tabId, ...logUrl(tab?.url), verdict: v.close ? "close" : "keep", reason: v.reason });
          return v.close ? tab : null;
        }),
      )
    ).filter(Boolean);
  let tabs = await stillSolved(solved, true);
  // A tabs hunt's live spreadsheet is every puzzle's: never close its last tab (user, 2026-12-14).
  // The solved spreadsheet's last tab may close (user, 2026-12-17).
  const tabsItems = new Set(solved.filter(keepsLastTab).map((s) => s.tabId));
  if (tabsItems.size) {
    const openSheets = await chrome.tabs.query({ url: "https://docs.google.com/spreadsheets/*" }).catch(() => []);
    const spared = keepOneSheetTab(tabs.filter((t) => tabsItems.has(t.id)), openSheets);
    for (const tabId of spared) debugLog("close.item", { kind: "sheet", tabId, verdict: "keep", reason: "last tab of its spreadsheet" });
    // The window loop below closes only what is in `tabs`.
    tabs = tabs.filter((t) => !spared.includes(t.id));
  }
  const closed = []; // what really closed, for the decision log
  for (const windowId of new Set(tabs.map((t) => t.windowId))) {
    // Re-check first (navigated away / dragged elsewhere), then size the window against what really closes.
    const candidates = await stillSolved(solved.filter((s) => tabs.some((t) => t.id === s.tabId && t.windowId === windowId)));
    const all = await chrome.tabs.query({ windowId }).catch(() => []);
    const { closing, needBlank } = planWindowClose(all, candidates, windowId);
    if (!closing.length) continue;
    // Re-check each tab now, before deciding on a blank tab, so none is left when nothing closes.
    const ready2 = (
      await Promise.all(
        closing.map(async (id) => (canClose(itemFor(id), await chrome.tabs.get(id).catch(() => null), isDashboardUrl, judgeFor(itemFor(id))) ? id : null)),
      )
    ).filter((id) => id !== null);
    if (ready2.length !== closing.length) continue; // something changed: leave this window for the next run
    if (needBlank) await chrome.tabs.create({ windowId, active: false }).catch(() => {});
    for (const tabId of closing) {
      // Final check immediately before removal: no other await between get and remove.
      const tab = await chrome.tabs.get(tabId).catch(() => null);
      if (canClose(itemFor(tabId), tab, isDashboardUrl, judgeFor(itemFor(tabId)))) {
        await chrome.tabs.remove(tabId).then(() => closed.push(tabId), () => {});
      }
    }
  }
  debugLog("close.closed", { tabIds: closed });
  if (keyTableVersion !== versionBefore) await refreshPanelTabs();
}

// The hunt whose board a dashboard message came from. Read from the tab as it is now: the dashboard is a
// single-page app, and `sender.url` can still be the address the page was first loaded on (the hunt list,
// or another hunt's board), which made Close solved act for the wrong hunt or for none.
async function pressedBoardHunt(sender) {
  const origin = await getOrigin();
  const tab = typeof sender.tab?.id === "number" ? await chrome.tabs.get(sender.tab.id).catch(() => null) : null;
  for (const url of [tab?.url, sender.tab?.url, sender.url]) {
    const uid = url ? parseHuntBoardUrl(url, origin) : null;
    if (uid) return uid;
  }
  return null;
}

async function handleDashboardAction(msg, sender) {
  await ready;
  const v = validateAction(msg, {
    senderId: sender.id,
    senderUrl: sender.url,
    senderHasTab: !!sender.tab,
    runtimeId: chrome.runtime.id,
    origin: await getOrigin(),
  });
  if (!v.ok) return;
  if (v.action === "work") await workOn(v.payload.sheetUrl, sender.tab);
  else if (v.action === "openPage") await openPage(v.payload.sheetUrl, v.payload.puzzleUrl, sender.tab);
  else if (v.action === "openPuzzle") {
    await queueOpen(() => openPuzzle(v.payload.name, [v.payload.sheetUrl, v.payload.puzzleUrl], sender.tab));
  } else if (v.action === "openRound") {
    if (v.payload.sheetUrls.length) await queueOpen(() => openRound(v.payload.name, v.payload.sheetUrls, sender.tab));
  } else if (v.action === "closeSolved") await closeSolved(await pressedBoardHunt(sender));
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  // "Work on this puzzle" also tries to open the side panel. This must run
  // synchronously, before any await, to stay inside the click's user gesture;
  // Chrome may still reject it, which is fine.
  if (msg && msg.action === "work" && sender.id === chrome.runtime.id && sender.tab) {
    // Open where the puzzle's tab already lives (registry is synchronous; falls back to the sender's window).
    const parsed = parseSheetUrl(msg.payload?.sheetUrl ?? "");
    const tabId = parsed ? registry.findFilesTab(parsed.spreadsheetId) : null;
    const entry = tabId === null ? null : registry.get(tabId);
    panelHost.open(panelWindow(entry, sender.tab.windowId));
  }
  handleDashboardAction(msg, sender).catch(() => {});
});

// ---- websocket ----
let ws = null;
let attempt = 0;
// A woken worker must resume the backoff, not restart it at 1 s: persist the counter.
let attemptTouched = false;
const attemptLoaded = chrome.storage.session
  .get({ reconnectAttempt: 0 })
  .then((r) => {
    if (!attemptTouched) attempt = resolveAttempt(r.reconnectAttempt);
  })
  .catch(() => {});
function setAttempt(n) {
  attemptTouched = true;
  attempt = n;
  chrome.storage.session.set({ reconnectAttempt: n }).catch(() => {});
}
let timer = null;

function setSocket(up) {
  if (socketUp !== up) {
    socketUp = up;
    broadcast({ type: "socket", connected: up });
    // (Re)connected: anything said while the link was down is missing from the lists.
    if (up) {
      ready.then(refetchWanted);
      ready.then(() => loadKeyTable());
    }
  }
}

// Fetch the key table when the dashboard origin is granted. True only when this call stored a
// table derived from a response (a hunts array, or a 404/405 from an older dashboard).
// A stored table that differs from the one before redoes the tab each open panel shows (a page
// may now match another puzzle), unless `refreshPanels` is false: the caller redoes them itself.
let keyGen = 0;
let keyTableVersion = 0; // bumped whenever a load stores a table that differs from the one before
async function loadKeyTable({ refreshPanels = true } = {}) {
  const gen = ++keyGen; // a later load, or a reset, supersedes this one
  const origin = await getOrigin();
  const granted = await chrome.permissions.contains({ origins: [origin + "/*"] }).catch(() => false);
  if (!granted) return false;
  const res = await apiGet(PAGE_KEYS_PATH);
  if (gen !== keyGen || (await getOrigin()) !== origin) return false; // superseded or switched while we awaited
  const next = keyTableUpdate(res, null);
  if (!next) return false;
  const changed = JSON.stringify(keyTable) !== JSON.stringify({ origin, hunts: next.hunts });
  keyTable = { origin, hunts: next.hunts };
  chrome.storage.session.set({ pageKeyTable: keyTable }).catch(() => {});
  if (changed) {
    keyTableVersion++;
    if (refreshPanels) await refreshPanelTabs();
  }
  return true;
}
const keyRefresher = createKeyRefresher({ refresh: () => loadKeyTable() });

// Single in-flight guard: connect() awaits before assigning `ws`, so concurrent callers
// (startup, permissions.onAdded, origin change, reconnect timer) must share one attempt.
let connecting = null;
let restartConnect = false;
function connect() {
  if (connecting) return connecting;
  connecting = doConnect()
    .catch(() => {})
    .finally(() => {
      connecting = null;
      if (restartConnect) {
        restartConnect = false;
        connect();
      }
    });
  return connecting;
}

// Drop the current socket without triggering its reconnect handler.
function detachSocket() {
  if (!ws) return;
  ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
  ws.close();
  ws = null;
}

async function doConnect() {
  clearTimeout(timer);
  timer = null;
  chrome.alarms.clear(RECONNECT_ALARM).catch(() => {});
  const origin = await getOrigin();
  // No host permission yet (fresh install): stay idle; permissions.onAdded reconnects.
  const granted = await chrome.permissions.contains({ origins: [origin + "/*"] }).catch(() => false);
  if (!granted) return;
  if (!needsSocket(ws?.readyState)) return; // another path already connected
  // Chrome withholds the session cookie from a service-worker websocket, so
  // authenticate with a fresh single-use ticket fetched over cookie-carrying HTTP.
  const t = await apiGet(WS_TICKET_PATH);
  if ((await getOrigin()) !== origin) return; // origin changed while we awaited: the restart handles it
  if (!t || t.authRequired || t.error || !t.ticket) {
    scheduleReconnect(); // logged out / dashboard unreachable: idle with backoff
    return;
  }
  if (!needsSocket(ws?.readyState)) return; // connected while we awaited the ticket
  detachSocket();
  try {
    ws = new WebSocket(wsUrl(origin, t.ticket));
  } catch {
    scheduleReconnect();
    return;
  }
  ws.onopen = () => {
    setAttempt(0);
    setSocket(true);
    currentPresence()
      .then((c) => presence().connected(c))
      .catch(() => {});
  };
  ws.onmessage = (e) => {
    let ev;
    try {
      ev = JSON.parse(e.data);
    } catch {
      return;
    }
    if (ev && ev.type === "ping") return; // server heartbeat: its arrival is what keeps the worker alive
    if (ev && ["message", "message_edit", "message_delete"].includes(ev.type)) {
      broadcast({ type: "event", event: ev });
      if (ev.type === "message") handleMessage(ev);
    } else if (ev && ev.type === "board" && ev.uid) {
      keyRefresher.changed();
      boardChanged(ev.uid);    } else if (ev && ev.type === "sheet_moved") {
      sheetsMoved(ev.puzzles);
    }
  };
  ws.onclose = () => {
    setSocket(false);
    scheduleReconnect();
  };
  ws.onerror = () => {}; // onclose follows
}

// Long waits go through chrome.alarms so the worker may sleep while logged out/unreachable.
const RECONNECT_ALARM = "puzzbot-reconnect";
async function scheduleReconnect() {
  await attemptLoaded;
  clearTimeout(timer);
  timer = null;
  chrome.alarms.clear(RECONNECT_ALARM).catch(() => {});
  const delay = backoffDelay(attempt);
  setAttempt(attempt + 1);
  if (reconnectVia(delay) === "alarm") chrome.alarms.create(RECONNECT_ALARM, { when: Date.now() + delay });
  else timer = setTimeout(connect, delay);
}
// Registered at top level so an alarm that wakes a fresh worker still reconnects.
// A periodic watchdog covers a dead link (e.g. after laptop sleep) with nothing else to wake the worker.
const WATCHDOG_ALARM = "puzzbot-watchdog";
chrome.alarms.get(WATCHDOG_ALARM).then((a) => {
  if (!a) chrome.alarms.create(WATCHDOG_ALARM, { periodInMinutes: 1 });
}).catch(() => {});
chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === RECONNECT_ALARM) connect();
  else if (alarm.name === WATCHDOG_ALARM && needsSocket(ws?.readyState)) {
    // No live events while the link is down: keep open panels' lists roughly current.
    if (ports.size) ready.then(refetchWanted);
    // A backoff retry already pending (timer or alarm) owns the schedule.
    if (timer !== null || (await chrome.alarms.get(RECONNECT_ALARM).catch(() => null))) return;
    connect();
  }
});

chrome.permissions.onAdded.addListener(() => {
  setAttempt(0);
  if (needsSocket(ws?.readyState)) connect();
});

// The dashboard origin changed: everything learned from the old one is wrong for the new one.
// Drop everything learned from the old origin and tell open panels to drop their
// history and composer.
async function resetDashboardState() {
  keyGen++; // an in-flight load must not store the old origin's table
  keyTable = { origin: null, hunts: [] }; // before anything awaits: nothing may read the old origin's table
  linkRequests.clear(); // a queued press would open the new dashboard's picker for the old one's press
  keyRefresher.cancel();
  await ready; // else the pending session hydration overwrites the reset state with the old origin's
  detachSocket();
  setSocket(false);
  lookupGen.reset(); // in-flight lookups against the old origin must not write back
  names.clear();
  failures.clear();
  failedFor.clear();
  registry = createRegistry();
  pageTabs = createPageTabs(); // the old server's puzzles
  overrides = createPageOverrides();
  pageMatches.clear();
  lastHunt = null; // the old origin's hunt
  chrome.storage.local.remove("lastHunt").catch(() => {});
  pressedPages.clear(); // pressed under the old origin's table
  await saveMarkersNow(); // the old origin's read markers, before switching
  markersVersion++;
  huntCache.clear();
  huntTitles.clear();
  huntSheetUrls.clear();
  huntFailed.clear();
  selfId = null; // the old origin's user
  clockSkewMs = 0; // the old origin's clock
  clearTimeout(graceTimer);
  graceTimer = null;
  portHunt.clear();
  peeks.clear();
  misses.clear();
  clearTimeout(undo?.timer);
  undo = null;
  await loadMarkers();
  persist();
  chrome.storage.session.set({ pageKeyTable: keyTable }).catch(() => {});
  updateBadge();
  broadcast({ type: "reset" });
}

async function switchOrigin() {
  registerDashboardScript();
  setAttempt(0);
  await resetDashboardState();
  if (connecting) restartConnect = true; // in-flight attempt abandons itself (origin re-check) then restarts
  else connect();
  scanOpenTabs();
  loadKeyTable();
}

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes[DEBUG_FLAG]) debugLog.set(changes[DEBUG_FLAG].newValue);
  if (area === "sync" && changes.dashboardOrigin) {
    switchOrigin();
  }
});

connect();
