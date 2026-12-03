import { parseSheetUrl } from "./sheetUrl.js";

// Is the cached registry entry still the answer for this URL? `page`: the tab is a hunt
// page the extension opened (looked up by its remembered sheet), not the sheet itself; an
// entry of the other kind is a different answer even for the same sheet.
export function cacheValid(entry, parsed, page = false) {
  return (
    !!entry &&
    !!parsed &&
    !!entry.page === page &&
    entry.spreadsheetId === parsed.spreadsheetId &&
    (entry.gid ?? null) === (parsed.gid ?? null)
  );
}

// Is the cached registry entry still the answer for the hunt board of `uid`? Not a
// hunt-sheet entry (the hunt's spreadsheet, same chat): kept, the board tab would pass for
// that spreadsheet and be reused for (navigated to) a Reference link.
export function huntCacheValid(entry, uid) {
  return (
    !!entry && entry.hunt_chat === true && entry.hunt_sheet !== true && !entry.spreadsheetId && !!uid && entry.hunt_uid === uid
  );
}

// Is `entry` the lookup for drawer puzzle `id` on hunt `uid`'s board? Keyed on the id
// asked for (`drawer`), not the answer's id: a mini answers with its minimeta.
export function drawerCacheValid(entry, id, uid) {
  return !!entry && entry.drawer === id && !!uid && entry.hunt_uid === uid;
}

// Does this URL need a fresh lookup (vs the cached registry entry)? A sheet URL
// whose spreadsheet/gid differs from the entry does; a non-sheet URL does not.
export function needsLookup(entry, url) {
  const parsed = parseSheetUrl(url ?? "");
  return !!parsed && !cacheValid(entry, parsed);
}

// Snapshot telling a panel that the tab's puzzle is being looked up: no puzzle,
// hence no reply target.
export function loadingSnapshot(tabId) {
  return { type: "puzzle", tabId, puzzle: null, channelNames: {}, state: "loading" };
}

// The channel a panel in `state` may post to / show; null unless state is "chat".
export function targetChannel(state, puzzle) {
  return state === "chat" && puzzle ? (puzzle.channel_id ?? null) : null;
}

// Most messages the panel keeps in memory (newest win).
export const MAX_MESSAGES = 300;
const cap = (list) => (list.length > MAX_MESSAGES ? list.slice(-MAX_MESSAGES) : list);

// Panel state name for a tab. `entry` is the stored puzzle (or undefined);
// `status` is the outcome of a failed lookup: "auth" | "error" | "notfound" | undefined.
// `dashboardPage`: the tab is a dashboard page that is not a hunt board (the hunt list, Manage...).
// The toolbar press does nothing there (classifyPress), so it is not "not_puzzle", whose notice
// invites one.
export function stateFor(entry, status, dashboardPage = false) {
  if (entry) {
    if (entry.bridge_enabled === false) return "unavailable";
    if (!entry.channel_id) return "no_channel";
    return "chat";
  }
  if (status === "auth") return "auth";
  if (status === "error") return "error";
  return dashboardPage ? "dashboard" : "not_puzzle";
}

export function isPuzzleUrl(url) {
  return !!url && parseSheetUrl(url) !== null;
}

// Which channel does a websocket event concern? null for events to ignore.
export function eventChannel(ev) {
  if (!ev || !["message", "message_edit", "message_delete"].includes(ev.type)) return null;
  return ev.channel_id ? String(ev.channel_id) : null;
}

// Apply a message event to an oldest-first message list, returning a new list.
// Ids are snowflake strings.
export function applyEvent(messages, ev) {
  if (ev.type === "message") {
    if (messages.some((m) => m.id === ev.message.id)) return messages;
    return cap([...messages, ev.message]);
  }
  if (ev.type === "message_edit") {
    return messages.map((m) => (m.id === ev.message.id ? { ...m, ...ev.message, edited_at: m.edited_at ?? new Date().toISOString() } : m));
  }
  if (ev.type === "message_delete") {
    return messages.filter((m) => m.id !== ev.message_id);
  }
  return messages;
}

// Should a snapshot for `tab` be posted to a panel living in `portWindowId`?
// Only the active tab of the panel's own window counts.
export function shouldDeliver(portWindowId, tab) {
  return !!tab && !!tab.active && tab.windowId === portWindowId;
}

// Is `next` the same render target as `prev` ({state, channelId})? If so the
// panel must not clear and refetch the chat.
export function sameTarget(prev, next) {
  return !!prev && !!next && prev.state === next.state && (prev.channelId ?? null) === (next.channelId ?? null);
}

// Combine a history response (oldest-first) with what happened while it was in
// flight: replay only the events recorded meanwhile (new messages, edits,
// deletes) over the response. Current state is deliberately not merged in: a
// message deleted while the socket was down would be resurrected.
export function mergeHistory(response, pendingEvents = []) {
  let out = [...response];
  for (const ev of pendingEvents) out = applyEvent(out, ev);
  return cap(out);
}
