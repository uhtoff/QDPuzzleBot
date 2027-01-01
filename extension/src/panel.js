import { rewriteMentions, tokenise, embedLines, emojiUrl, stripMarkers } from "./lib/discordText.js";
import { isBlank, messageView, isBangCommand, errorText } from "./lib/format.js";
import { canCompose, validate, draftAfterSend } from "./lib/composer.js";
import { applyEvent, eventChannel, sameTarget, mergeHistory, targetChannel } from "./lib/panelState.js";
import { attachmentView } from "./lib/attachments.js";
import { messagesPath, safeAvatarUrl } from "./lib/origin.js";
import { paginate, rowBadge, rowMessage, rowText, rowTime } from "./lib/unreadList.js";
import { apiGet, apiSend, getOrigin } from "./api.js";
import { linkRequestFits, dropsLinkOnUpdate } from "./lib/linkRequest.js";
import { linkPath, linkBody, linkedMessage, sharedPageNotice, dropRequestOnActivate, pickerMatchFields, filterPuzzles, linkConfirm, moveConflictNotice, pageHolders, unlinkBody, unlinkConfirm, unlinkNotice, pageMatchRequest, huntLabel, linkConflict, pickerView, pickerLoadNotice, pageOffers, correctionRequest, pickerActions, kindBadge, showGeneralRow, shouldLogFeedback, feedbackBody, linkResultNotice } from "./lib/linkPicker.js";
import { updateHowTo, updateNotice } from "./lib/updateStatus.js";
import { siteOrigin, PAGE_FEEDBACK_PATH } from "./lib/pageKeys.js";
import { headLinks } from "./lib/headLinks.js";
import { DISCORD_ORIGINS } from "./lib/linkTabs.js";

const KIND_COMMAND = 3;
const POLL_MS = 15000;
const head = document.getElementById("head");
const notice = document.getElementById("notice");
const log = document.getElementById("log");
const composer = document.getElementById("composer");
const draft = document.getElementById("draft");
const sendBtn = document.getElementById("send");
const composerError = document.getElementById("composer-error");
const peekBar = document.getElementById("peek");
const unreadBox = document.getElementById("unread");

let channelId = null;
let messages = [];
let socketUp = false;
let pollTimer = null;
let loadSeq = 0;
let setStateSeq = 0; // newer setState invalidates this one's awaited notices
let pendingEvents = []; // live events seen while a history load is in flight

function showNotice(text, href) {
  notice.replaceChildren();
  if (!text) {
    notice.hidden = true;
    return;
  }
  if (href) {
    const a = document.createElement("a");
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = text;
    notice.append(a);
  } else {
    notice.textContent = text;
  }
  notice.hidden = false;
}

let currentPuzzle = null;
let channelNames = {};
let dashOrigin = null; // refreshed in loadMessages; used for attachment links

// An <a> opening *href* (already http(s)-checked) in a new tab, showing *text*.
function newTabLink(href, text) {
  const a = document.createElement("a");
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.textContent = text;
  return a;
}

// Mentions, shortcodes, bold, code, links and custom emoji as DOM nodes; never innerHTML.
// With links: false a link is its plain text, for text inside a button (an unread
// row): a link can't sit inside a button, and its clicks would also work the row.
function appendInline(parent, raw, { links = true } = {}) {
  const cleaned = rewriteMentions(raw, (id) => channelNames[id] || (id === currentPuzzle?.channel_id ? currentPuzzle.name : null), { keepCustomEmoji: true });
  for (const seg of tokenise(cleaned)) {
    if (seg.emoji) {
      const img = document.createElement("img");
      img.className = "emoji";
      img.src = emojiUrl(seg.emoji);
      img.alt = seg.text;
      img.title = seg.text;
      parent.append(img);
    } else if (seg.href) {
      parent.append(links ? newTabLink(seg.href, seg.text) : seg.text);
    } else if (seg.bold || seg.code) {
      const span = document.createElement(seg.code ? "code" : "strong");
      span.textContent = seg.text;
      parent.append(span);
    } else parent.append(seg.text);
  }
}

function renderMessage(m) {
  const v = messageView(m);
  const row = document.createElement("div");
  row.className = "msg" + (m.kind === KIND_COMMAND || isBangCommand(v.text) ? " dim" : "");
  const url = safeAvatarUrl(v.avatar);
  if (url) {
    const img = document.createElement("img");
    img.className = "avatar";
    img.src = url;
    img.alt = "";
    row.append(img);
  } else {
    const ph = document.createElement("div");
    ph.className = "avatar";
    row.append(ph);
  }
  const body = document.createElement("div");
  body.className = "body";
  const meta = document.createElement("div");
  meta.className = "meta";
  const who = document.createElement("strong");
  who.textContent = v.author ?? "";
  const when = document.createElement("time");
  const d = v.time ? new Date(v.time) : null;
  when.textContent = d && !isNaN(d) ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
  meta.append(who, " ", when);
  const text = document.createElement("div");
  text.className = "text";
  appendInline(text, v.text);
  body.append(meta, text);
  for (const e of Array.isArray(m.embeds) ? m.embeds : []) {
    const lines = embedLines(e);
    if (!lines.length) continue;
    const box = document.createElement("div");
    box.className = "embed";
    for (const l of lines) {
      const d = document.createElement("div");
      d.className = "embed-" + l.kind;
      // A linked title is the link's plain text: its own markup could hold
      // another link, and links don't nest.
      if (l.href) d.append(newTabLink(l.href, stripMarkers(l.text)));
      else appendInline(d, l.text);
      box.append(d);
    }
    body.append(box);
  }
  if (isBlank(m)) {
    text.textContent = "(no text)";
    text.classList.add("attach");
  }
  if (Array.isArray(m.attachments)) {
    for (const att of m.attachments) {
      const view = attachmentView(att, dashOrigin);
      const line = document.createElement("div");
      line.className = "attach";
      if (view.href) {
        const a = document.createElement("a");
        a.href = view.href;
        a.target = "_blank";
        a.rel = "noopener";
        a.textContent = view.text;
        line.append(a);
      } else line.textContent = view.text;
      body.append(line);
    }
  }
  row.append(body);
  return row;
}

function renderLog() {
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  log.replaceChildren(...messages.map(renderMessage));
  if (atBottom) log.scrollTop = log.scrollHeight;
}

async function loadMessages() {
  if (!channelId) return;
  const seq = ++loadSeq;
  pendingEvents = [];
  dashOrigin = await getOrigin();
  const res = await apiGet(messagesPath(channelId));
  if (seq !== loadSeq) return;
  if (res.authRequired) return setState({ state: "auth" });
  if (res.error) return showNotice("Could not load messages (" + res.error + ")");
  showNotice("");
  messages = mergeHistory(res.messages ?? [], pendingEvents);
  pendingEvents = [];
  renderLog();
  log.scrollTop = log.scrollHeight;
}

function schedulePoll() {
  clearInterval(pollTimer);
  pollTimer = null;
  if (channelId && !socketUp) pollTimer = setInterval(loadMessages, POLL_MS);
}

let current = null; // {state, channelId}
let sending = false;

function showComposerError(code) {
  composerError.textContent = code ? errorText(code) : "";
  composerError.hidden = !code;
}

function updateComposer(state, puzzle) {
  const show = canCompose(state, puzzle);
  if (composer.hidden === show) showComposerError(null);
  composer.hidden = !show;
}

async function sendDraft() {
  if (sending || !channelId) return;
  const v = validate(draft.value);
  if (!v.ok) return showComposerError(v.code === "empty" ? null : v.code);
  showComposerError(null);
  const target = channelId;
  const sentDraft = draft.value;
  sending = true;
  sendBtn.disabled = true;
  try {
    const res = await apiSend("/api/channels/" + encodeURIComponent(target) + "/messages", "POST", { content: v.content });
    if (target !== channelId) return;
    if (res.authRequired) return setState({ state: "auth" });
    if (res.error) return showComposerError(res.error);
    draft.value = draftAfterSend(draft.value, sentDraft);
  } finally {
    sending = false;
    sendBtn.disabled = false;
  }
}

composer.addEventListener("submit", (e) => {
  e.preventDefault();
  sendDraft();
});
draft.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    sendDraft();
  }
});

async function setState({ state, puzzle, channelNames: names }) {
  currentPuzzle = puzzle ?? null;
  channelNames = names ?? {};
  const next = { state, channelId: targetChannel(state, puzzle) };
  const same = sameTarget(current, next);
  current = next;
  renderHead(puzzle, state);
  updateComposer(state, puzzle);
  if (same) {
    renderLog(); // names may have arrived
    return;
  }
  channelId = next.channelId;
  loadSeq++; // target changed: discard any pending history load for the old one
  const stateSeq = ++setStateSeq;
  pendingEvents = [];
  draft.value = "";
  showComposerError(null);
  messages = [];
  log.replaceChildren();
  if (state === "loading") showNotice("Loading\u2026");
  else if (state === "not_puzzle") showNotice("This page isn't linked to a puzzle or a group. Press the toolbar button to link it.");
  else if (state === "dashboard") showNotice("Open a hunt's board to see its chat here.");
  else if (state === "no_channel") showNotice(puzzle?.group_chat ? "This group has no chat yet." : "This puzzle has no Discord channel.");
  else if (state === "error") {
    const origin = await getOrigin();
    const ok = await chrome.permissions.contains({ origins: [origin + "/*"] }).catch(() => true);
    if (stateSeq !== setStateSeq) return;
    showNotice(ok ? "Could not reach the dashboard. Check the extension options." : "Grant access to the dashboard in the extension Options.");
  } else if (state === "unavailable") showNotice("Chat unavailable \u2014 open in Discord.", puzzle?.discord_url);
  else if (state === "auth") {
    const origin = await getOrigin();
    if (stateSeq !== setStateSeq) return;
    showNotice("Log in to the dashboard", origin);
  } else showNotice("");
  schedulePoll();
  if (state === "chat") loadMessages();
}

function renderHead(puzzle, state) {
  const title = el("span", "h-title", puzzle ? puzzle.name + (puzzle.solved && !puzzle.solution ? " (solved)" : "") : "");
  if (puzzle?.solved && puzzle.solution) title.append(el("span", "chip-ok", "✓ Solved · " + puzzle.solution));
  const box = el("span", "h-links");
  head.replaceChildren(title, box);
  for (const l of headLinks(state === "loading" ? null : puzzle)) {
    const a = document.createElement("a");
    a.href = l.url;
    a.target = "_blank";
    a.rel = "noopener";
    a.className = "h-link h-" + l.kind;
    a.title = l.label;
    a.setAttribute("aria-label", l.label);
    a.append(icon(l.paths));
    a.addEventListener("click", (e) => openHeadLink(e, l, puzzle));
    box.append(a);
  }
}

// A plain click reuses a tab already on the link (the background picks it); a modified or
// middle click keeps the browser's own new-tab behaviour. Discord tabs can only be found once
// discord.com is granted: asked on the first Discord click (inside the click, which the
// browser requires), and not asked again here once declined.
let discordAsked = false;
chrome.storage.local.get({ discordTabsAsked: false }).then((r) => (discordAsked = r.discordTabsAsked === true)).catch(() => {});
function openHeadLink(e, link, puzzle) {
  if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  const open = () => {
    if (!port || windowId === null) return void window.open(link.url, "_blank", "noopener"); // between reconnects
    post({ type: "openLink", kind: link.kind, url: link.url, sheetUrl: puzzle?.sheet_url ?? null });
  };
  if (link.kind !== "discord" || discordAsked) return open();
  discordAsked = true;
  chrome.storage.local.set({ discordTabsAsked: true }).catch(() => {});
  chrome.permissions.request({ origins: DISCORD_ORIGINS }).catch(() => false).then(open);
}

const SVG = "http://www.w3.org/2000/svg";
function icon(paths) {
  const svg = document.createElementNS(SVG, "svg");
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: "16", height: "16", fill: "none", stroke: "currentColor", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" })) svg.setAttribute(k, v);
  for (const d of paths) {
    const p = document.createElementNS(SVG, "path");
    p.setAttribute("d", d);
    svg.append(p);
  }
  return svg;
}

let port = null;
let windowId = null;

function post(msg) {
  if (!port || windowId === null) return;
  try {
    port.postMessage({ ...msg, windowId });
  } catch {
    /* disconnected; onDisconnect reconnects */
  }
}

const askState = () => post({ type: "get" });

// ---- unread list and peek bar ----
// The background sends {type: "unread", huntUid, rows, totals, undo, peek}; rows are
// the hunt's chats with news, newest first, without the one this panel shows.
const OPEN_KEY = "unreadListOpen";
let unreadMsg = { huntUid: null, huntName: null, rows: [], totals: { puzzles: 0, messages: 0, solved: 0 }, undo: 0, peek: null };
let listOpen = false;
let listPage = 0;
let topChannel = null; // first row's channel: a new arrival at the top returns to page 1
let lastMessages = 0;
let peeking = null; // {huntUid, channelId} while this panel shows a chat that is not the tab's

chrome.storage.local
  .get({ [OPEN_KEY]: false })
  .then((r) => {
    listOpen = r[OPEN_KEY] === true;
    renderUnread(false);
  })
  .catch(() => {});

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

// A name as the link list shows it, with the dashboard's badge (kindBadge) beside it: a group and its meta
// often have the same name.
function nameEl(tag, cls, text, badge) {
  const node = el(tag, cls, text);
  if (badge) node.append(" ", el("span", `p-badge p-${badge}`, badge));
  return node;
}

function button(cls, text, onClick, label) {
  const b = el("button", cls, text);
  b.type = "button";
  if (label) b.setAttribute("aria-label", label);
  b.addEventListener("click", onClick);
  return b;
}

function ago(iso) {
  const t = iso ? Date.parse(iso) : NaN;
  if (Number.isNaN(t)) return "";
  const m = Math.max(0, Math.floor((Date.now() - t) / 60000));
  return m < 1 ? "now" : m < 60 ? m + "m" : Math.floor(m / 60) + "h";
}

const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
const peekAt = (ch) => post({ type: "peek", huntUid: unreadMsg.huntUid, channelId: ch.channel_id });
const goTo = (huntUid, channelId) => post({ type: "goto", huntUid, channelId });

function renderRow(ch) {
  const li = el("li", ch.newly_solved ? "solved" : "");
  const row = el("button", "u-row");
  row.type = "button";
  row.title = "Click to look · Ctrl/⌘-click to go to its tab";
  const name = el("span", "u-name", ch.name);
  if (ch.rounds?.length) name.append(el("span", "u-round", ch.rounds.join(", ")));
  const prev = el("span", "u-prev");
  appendInline(prev, rowText(ch), { links: false });
  row.append(el("span", "badge", rowBadge(ch)), name, el("span", "u-time", ago(rowTime(ch))), el("span"), prev);
  const extra = rowMessage(ch);
  if (extra) {
    const msg = el("span", "u-prev u-msg");
    appendInline(msg, extra, { links: false });
    row.append(el("span"), msg);
  }
  row.addEventListener("click", (e) => (e.ctrlKey || e.metaKey ? goTo(unreadMsg.huntUid, ch.channel_id) : peekAt(ch)));
  row.addEventListener("mousedown", (e) => {
    if (e.button === 1) e.preventDefault(); // no autoscroll: middle-click goes to the tab
  });
  row.addEventListener("auxclick", (e) => {
    if (e.button !== 1) return;
    e.preventDefault();
    goTo(unreadMsg.huntUid, ch.channel_id);
  });
  li.append(row, button("u-go", "↗", () => goTo(unreadMsg.huntUid, ch.channel_id), "Go to " + ch.name));
  return li;
}

function spacerRow() {
  const li = el("li", "u-spacer");
  const row = el("div", "u-row");
  row.append(el("span", "badge", "0"), el("span", "u-name", "–"), el("span", "u-time", "–"), el("span"), el("span", "u-prev", "–"));
  li.append(row);
  return li;
}

function renderUnread(fresh) {
  const { huntUid, huntName, rows, totals: t, undo } = unreadMsg;
  unreadBox.replaceChildren();
  unreadBox.classList.toggle("open", listOpen);
  if (!huntUid || (!rows.length && !undo)) {
    unreadBox.hidden = true;
    return;
  }
  unreadBox.hidden = false;
  if (!rows.length) {
    const done = el("div", "u-done");
    done.append(el("span", null, "Marked " + plural(undo, "chat", "chats") + " read"), button("u-mark", "Undo", () => post({ type: "undoMarkAll" })));
    unreadBox.append(done);
    return;
  }
  const toggle = button("u-toggle" + (fresh && !listOpen ? " fresh" : ""), null, () => {
    listOpen = !listOpen;
    chrome.storage.local.set({ [OPEN_KEY]: listOpen }).catch(() => {});
    renderUnread(false);
  });
  toggle.setAttribute("aria-expanded", String(listOpen));
  const label = el("span");
  label.append("New in ", el("b", null, String(t.puzzles)), t.puzzles === 1 ? " chat · " : " chats · ", el("b", null, String(t.messages)), " unread");
  if (huntName) toggle.append(el("span", "u-hunt", huntName));
  toggle.append(el("span", "chev", "▸"), label);
  if (t.solved) toggle.append(el("span", "chip-ok", "✓ " + t.solved + " solved"));
  unreadBox.append(toggle);
  if (!listOpen) return;
  const p = paginate(rows, listPage);
  listPage = p.page;
  const ul = el("ul", "u-list");
  for (const ch of p.slice) ul.append(renderRow(ch));
  for (let i = 0; i < p.pad; i++) ul.append(spacerRow());
  const foot = el("div", "u-foot");
  foot.append(button("u-mark", "✓ Mark all read", () => post({ type: "markAllRead" })));
  if (p.pages > 1) {
    const pager = el("div", "u-pager");
    const prev = button(null, "‹", () => {
      listPage--;
      renderUnread(false);
    }, "Previous page");
    const next = button(null, "›", () => {
      listPage++;
      renderUnread(false);
    }, "Next page");
    prev.disabled = p.page === 0;
    next.disabled = p.page === p.pages - 1;
    pager.append(prev, el("span", null, p.from + "–" + p.to + " of " + p.total), next);
    foot.append(pager);
  }
  unreadBox.append(ul, foot);
}

function renderPeek(peek) {
  peekBar.replaceChildren();
  peekBar.hidden = !peek;
  if (!peek) return;
  const back = button(null, "← Back to " + (peek.name ?? "your tab"), () => post({ type: "peek", huntUid: null, channelId: null }));
  if (peek.unread > 0) back.append(el("span", "badge", peek.unread > 99 ? "99+" : String(peek.unread)));
  peekBar.append(
    el("span", "why", "Looking at a different chat from your tab"),
    button("primary", currentPuzzle?.id ? "Go to puzzle ↗" : "Go to its tab ↗", () => currentPuzzle && goTo(currentPuzzle.hunt_uid, currentPuzzle.channel_id)),
    back,
  );
}

function onUnread(msg) {
  const rows = Array.isArray(msg.rows) ? msg.rows : [];
  if ((rows[0]?.channel_id ?? null) !== topChannel) {
    topChannel = rows[0]?.channel_id ?? null;
    listPage = 0;
  }
  const messagesNow = msg.totals?.messages ?? 0;
  const fresh = messagesNow > lastMessages;
  lastMessages = messagesNow;
  unreadMsg = { huntUid: msg.huntUid ?? null, huntName: msg.huntName ?? null, rows, totals: msg.totals ?? unreadMsg.totals, undo: msg.undo ?? 0, peek: msg.peek ?? null };
  renderUnread(fresh);
  renderPeek(unreadMsg.peek);
}

// Ages ("4m") go stale while nothing arrives.
setInterval(() => {
  if (listOpen && !unreadBox.hidden) renderUnread(false);
}, 60000);

// ---- link picker ("Link this page to...") ----
// The background sends {type: "link", kind, tabId, windowId, url, title, linkUrl, hintUid}.
const pickerBox = document.getElementById("picker");
const relinkBar = document.getElementById("relink");
const linkNote = document.getElementById("link-note");
let linkReq = null; // the request being worked on
let pickerSeq = 0;
let busy = false; // a write is in flight
let pickerOrigin = null; // the dashboard the picker's list came from
let pickerHuntUid = null; // the hunt whose list is showing

function dropLink() {
  linkReq = null;
  pickerOrigin = null;
  relinkBar.hidden = true;
  closePicker();
}

// A link result the solver should know about once the picker has closed (linkResultNotice). Kept
// apart from #notice, which a chat switch or message poll clears; dismissed by hand, or replaced
// when the picker opens again.
function showLinkNote(text) {
  linkNote.replaceChildren();
  linkNote.hidden = !text;
  if (!text) return;
  linkNote.append(el("span", "u-text", text), button(null, "\u00d7", () => showLinkNote(null), "Dismiss"));
}

function closePicker() {
  busy = false;
  pickerSeq++;
  pickerBox.hidden = true;
  pickerBox.replaceChildren();
  document.body.classList.remove("picking");
}

function pickerHeader(title) {
  const head = el("div", "p-head");
  head.append(title, button("p-close", "×", closePicker, "Close"));
  return head;
}

function pickerMessage(text, href) {
  pickerBox.replaceChildren(pickerHeader(el("span", "p-title", "Link this page")));
  const m = el("div", "p-msg");
  if (href) m.append(newTabLink(href, text));
  else m.textContent = text;
  pickerBox.append(m);
}

async function loadPicker(huntUid) {
  const req = linkReq;
  const seq = ++pickerSeq;
  relinkBar.hidden = true;
  showLinkNote(null);
  pickerBox.hidden = false;
  document.body.classList.add("picking");
  pickerMessage("Loading\u2026");
  const origin = (pickerOrigin = await getOrigin());
  const r = pageMatchRequest({ ...pickerMatchFields(req), huntUid, hintUid: req.hintUid });
  const res = await apiSend(r.path, "POST", r.body, origin); // pinned: the list belongs to this dashboard
  if (seq !== pickerSeq) return;
  if (res.authRequired) return pickerMessage("Log in to the dashboard", await getOrigin());
  const unsupported = pickerLoadNotice(res, huntUid);
  if (unsupported) return pickerMessage(unsupported);
  if (res.error && res.error !== "bad_url") return pickerMessage("Could not load the hunt's list (" + res.error + ")");
  const view = pickerView(res);
  if (view.mode === "notice") pickerMessage(view.text);
  else if (view.mode === "choose_hunt") renderChooser(view.candidates);
  else renderPuzzleList(view);
}

function renderChooser(candidates) {
  pickerBox.replaceChildren(pickerHeader(el("span", "p-title", "Which hunt is this page for?")));
  if (!candidates.length) {
    pickerBox.append(el("div", "p-msg", "No active hunts."));
    return;
  }
  const ul = el("ul", "p-list");
  for (const h of candidates) {
    const li = el("li");
    const row = button("p-row", null, () => loadPicker(h.uid));
    row.append(el("span", "p-name", huntLabel(h)));
    li.append(row);
    ul.append(li);
  }
  pickerBox.append(ul);
}

function renderPuzzleList(view) {
  pickerHuntUid = view.hunt.uid;
  const hunt = el("div", "p-hunt", huntLabel(view.hunt) + " \u00b7 ");
  hunt.append(button("p-link", "Change hunt", () => renderChooser(view.candidates)));
  const filter = el("input", "p-filter");
  filter.type = "search";
  filter.placeholder = "Filter puzzles and groups";
  filter.setAttribute("aria-label", "Filter puzzles and groups");
  const ul = el("ul", "p-list");
  const draw = () => {
    ul.replaceChildren();
    const shown = filterPuzzles(view.rows, filter.value);
    if (!shown.length) {
      ul.append(el("li", "p-msg", view.rows.length ? "No matches." : "No puzzles or groups in this hunt yet."));
      return;
    }
    if (showGeneralRow(linkReq, view.hunt.uid) && !filter.value.trim()) {
      const li = el("li");
      const row = el("div", "p-row p-item");
      const actions = el("div", "p-actions");
      actions.append(button("p-act primary", "Show here", () => showGeneral(view)));
      row.append(el("span", "p-name", "General (hunt chat)"), actions);
      li.append(row);
      ul.append(li);
    }
    // The page is exactly these puzzles' and groups' stored link: offer to remove it, the way out of a wrong link.
    if (!filter.value.trim() && linkReq) {
      for (const p of pageHolders(view.rows, linkReq.linkUrl ?? linkReq.url)) {
        const li = el("li");
        const row = el("div", "p-row p-item");
        const actions = el("div", "p-actions");
        actions.append(button("p-act", "Remove its link", () => askUnlink(p)));
        row.append(nameEl("span", "p-name", `This isn't ${p.name}'s page`, kindBadge(p)), actions);
        li.append(row);
        ul.append(li);
      }
    }
    for (const p of shown) {
      const li = el("li");
      // Name (and "group", "set") on the first line, the row's buttons together on the second.
      const row = el("div", "p-row p-item");
      row.append(nameEl("span", "p-name", p.name, kindBadge(p)));
      if (p.set) row.append(el("span", "p-tag", "set"));
      const actions = el("div", "p-actions");
      for (const action of pickerActions(linkReq)) {
        actions.append(
          action === "show_here"
            ? button("p-act primary", "Show its chat here", () => showHere(view, p))
            : button("p-act", "Make this its page", () => pickRow(p, view.rows)),
        );
      }
      row.append(actions);
      li.append(row);
      ul.append(li);
    }
  };
  filter.addEventListener("input", draw);
  draw();
  pickerBox.replaceChildren(pickerHeader(el("span", "p-title", "Link this page to\u2026")), hunt, filter, ul);
  filter.focus();
}

// "Show its chat here": a per-page override in the background, no write to the dashboard.
function showHere(view, p) {
  const req = linkReq;
  if (busy || !req) return;
  post({ type: "showHere", tabId: req.tabId, url: req.url, target: p.group ? { huntUid: view.hunt.uid, groupId: p.id } : { huntUid: view.hunt.uid, puzzleId: p.id, sheetUrl: p.sheet_url ?? null } });
  logFeedback(req, view.hunt.uid, p, "show_here");
  closePicker();
}

function showGeneral(view) {
  const req = linkReq;
  if (busy || !req) return;
  post({ type: "showHere", tabId: req.tabId, url: req.url, target: { huntUid: view.hunt.uid, general: true } });
  closePicker();
}

// Fire-and-forget: the log must never slow or fail the correction itself.
// It goes to the dashboard that listed the puzzle, like the picker's other writes.
// The log is about telling puzzles apart, so a group chosen is not in it.
function logFeedback(req, huntUid, row, action, origin = pickerOrigin) {
  if (row.group || !shouldLogFeedback(req, row.id)) return;
  apiSend(PAGE_FEEDBACK_PATH, "POST", feedbackBody({ req, huntUid, puzzleId: row.id, action }), origin).catch(() => {});
}

// *rows* is the list the row came from: another of its kind there holding this exact address makes
// the link a move, confirmed first (one row covers a replace of the chosen one's own link too).
async function pickRow(p, rows) {
  const req = linkReq;
  if (busy || !req) return;
  const url = req.linkUrl ?? req.url;
  const confirm = linkConfirm(p, rows, url);
  const note = sharedPageNotice(p, rows, url);
  if (confirm) return askReplace(p, confirm, note);
  return doLink(p, p.url ?? "", null, note);
}

// Inline confirm in place of the list: Cancel returns to it, unchanged.
function askReplace(p, confirm, note) {
  const req = linkReq;
  const seq = pickerSeq;
  const row = el("div", "p-confirm");
  row.append(
    el("div", "p-msg", confirm.text),
    button("primary", confirm.button, () => {
      if (seq === pickerSeq && !busy && linkReq === req) doLink(p, p.url ?? "", confirm.move, note);
    }),
    button(null, "Cancel", () => {
      if (seq !== pickerSeq || busy) return;
      row.remove();
      pickerBox.querySelectorAll(".p-list, .p-filter").forEach((n) => (n.hidden = false));
    }),
  );
  pickerBox.querySelectorAll(".p-confirm").forEach((n) => n.remove()); // only one confirm row at a time
  pickerBox.querySelectorAll(".p-list, .p-filter").forEach((n) => (n.hidden = true));
  pickerBox.append(row);
}

// "Remove its link": an inline confirm in place of the list, like a replace.
function askUnlink(p) {
  const req = linkReq;
  const seq = pickerSeq;
  if (busy || !req) return;
  const confirm = unlinkConfirm(p);
  const row = el("div", "p-confirm");
  row.append(
    el("div", "p-msg", confirm.text),
    button("primary", confirm.button, () => {
      if (seq === pickerSeq && !busy && linkReq === req) doUnlink(p);
    }),
    button(null, "Cancel", () => {
      if (seq !== pickerSeq || busy) return;
      row.remove();
      pickerBox.querySelectorAll(".p-list, .p-filter").forEach((n) => (n.hidden = false));
    }),
  );
  pickerBox.querySelectorAll(".p-confirm").forEach((n) => n.remove()); // only one confirm row at a time
  pickerBox.querySelectorAll(".p-list, .p-filter").forEach((n) => (n.hidden = true));
  pickerBox.append(row);
}

// The write goes to the dashboard that listed the puzzle, like the picker's other writes.
async function doUnlink(p) {
  const req = linkReq;
  if (busy || !req) return;
  const huntUid = pickerHuntUid;
  const origin = pickerOrigin;
  if ((await getOrigin()) !== origin) return dropLink();
  if (busy || linkReq !== req) return;
  busy = true;
  const seq = pickerSeq;
  pickerBox.querySelectorAll(".p-row, .p-act, .p-confirm button").forEach((b) => (b.disabled = true));
  const res = await apiSend(linkPath(p), "POST", unlinkBody(p), origin);
  const current = seq === pickerSeq; // false once the view moved on
  if (current) busy = false;
  if (res.authRequired) return current ? pickerMessage("Log in to the dashboard", await getOrigin()) : undefined;
  if (res.error) return current ? pickerMessage(unlinkNotice(res, p)) : undefined;
  if (current) closePicker();
  if (current) showLinkNote(unlinkNotice(res, p));
  // The background forgets this tab as that page and re-reads the links, so the page re-matches.
  post({ type: "unlinked", tabId: req.tabId, huntUid, ...linkedMessage(p, null) });
}

// Someone changed the chosen one's link after the list loaded: confirm before replacing theirs.
function askConflict(p, currentUrl, move, note) {
  const req = linkReq;
  const seq = pickerSeq;
  const kind = p.group ? "group" : "puzzle";
  const row = el("div", "p-confirm");
  row.append(
    el("div", "p-msg", currentUrl ? `Someone changed this ${kind}'s link to ${currentUrl}. Replace it?` : `Someone removed this ${kind}'s link. Link it here?`),
    button("primary", "Replace", () => {
      if (seq === pickerSeq && !busy && linkReq === req) doLink(p, currentUrl, move, note);
    }),
    button(null, "Cancel", () => {
      if (seq !== pickerSeq || busy) return;
      row.remove();
      pickerBox.querySelectorAll(".p-row, .p-act").forEach((b) => (b.disabled = false));
      pickerBox.querySelectorAll(".p-list, .p-filter").forEach((n) => (n.hidden = false));
    }),
  );
  pickerBox.querySelectorAll(".p-confirm").forEach((n) => n.remove()); // only one confirm row at a time
  pickerBox.querySelectorAll(".p-list, .p-filter").forEach((n) => (n.hidden = true));
  pickerBox.append(row);
}

// *move* ({ clearIds }) is a confirmed move: the server also clears those links, or refuses. *note* is
// what to say once it is saved (sharedPageNotice).
async function doLink(p, expectedUrl, move, note) {
  const req = linkReq;
  if (busy || !req) return;
  const huntUid = pickerHuntUid; // the list's hunt, before any await can move the picker on
  const origin = pickerOrigin; // the list's dashboard: the write is pinned to it
  // The list came from another dashboard than the one now selected: start over.
  if ((await getOrigin()) !== origin) return dropLink();
  if (busy || linkReq !== req) return;
  // The tab may have moved on since the press: a link for another page is not this one's.
  const tab = await chrome.tabs.get(req.tabId).catch(() => null);
  if (busy || linkReq !== req) return;
  if (!linkRequestFits(req, tab)) return dropLink();
  const url = req.linkUrl ?? req.url;
  busy = true;
  const seq = pickerSeq;
  pickerBox.querySelectorAll(".p-row, .p-act").forEach((b) => (b.disabled = true));
  const res = await apiSend(linkPath(p), "POST", linkBody(p, url, expectedUrl, move), origin);
  const current = seq === pickerSeq; // false once the view moved on
  if (current) busy = false;
  const conflict = linkConflict(res);
  if (conflict) return current ? askConflict(p, conflict.currentUrl, move, note) : undefined;
  const moved = moveConflictNotice(res, p);
  if (moved) return current ? pickerMessage(moved) : undefined;
  if (res.authRequired) return current ? pickerMessage("Log in to the dashboard", await getOrigin()) : undefined;
  if (res.error) return current ? pickerMessage("Could not link the page (" + res.error + ")") : undefined;
  logFeedback(req, huntUid, p, "make_page", origin);
  if (current) closePicker();
  if (current) showLinkNote([linkResultNotice(res), note].filter(Boolean).join(" ") || null);
  // The background shows the chosen chat at once.
  post({ type: "linked", tabId: req.tabId, huntUid, ...linkedMessage(p, move), openUrl: req.linkUrl ?? null, pageUrl: req.url });
}

// ---- grant banner ("Show chat on every <site> page?") ----
// The background decides when to offer (pageKeys.js grantOfferFor / pressContext) and sends the
// site as `grantSite` on a puzzle or link message; this only renders it.
const grantBar = document.getElementById("grant");

function renderGrant(site) {
  grantBar.replaceChildren();
  grantBar.hidden = !site;
  if (!site) return;
  grantBar.append(
    el("span", "g-text", "Show chat on every " + site + " page?"),
    button("primary", "Allow", async () => {
      // First await: the browser only asks from inside the click. The background's
      // permissions.onAdded refreshes the key table and this panel.
      await chrome.permissions.request({ origins: [siteOrigin(site)] }).catch(() => false);
      renderGrant(null);
    }),
    button(null, "Not now", () => {
      post({ type: "grantDismiss", site });
      renderGrant(null);
    }),
  );
}

// ---- "Not this puzzle?" / "Which puzzle is this page?" under the head ----
// pageOffers decides what shows; this only renders it. Each opens the picker as a correction.
const correctBar = document.getElementById("correct");
let lastSnap = null;

function renderCorrect() {
  correctBar.replaceChildren();
  const offers = pageOffers(lastSnap);
  if (offers.whichPuzzle) correctBar.append(el("span", "c-text", "Which puzzle is this page?"), " ");
  if (offers.notThis || offers.whichPuzzle) {
    correctBar.append(button("p-link", offers.notThis ? (lastSnap.puzzle.group_chat ? "Not this group?" : "Not this puzzle?") : "Choose a puzzle", () => {
      const req = correctionRequest(lastSnap, windowId);
      if (req) onLink(req);
    }));
  }
  correctBar.hidden = !correctBar.childNodes.length;
}

function onLink(msg) {
  linkReq = msg;
  if (msg.grantSite) renderGrant(msg.grantSite);
  closePicker();
  if (msg.kind === "relink") {
    const text = el("span", "r-text", msg.linkedTo ? "Linked to " : "This page is linked");
    if (msg.linkedTo) text.append(nameEl("b", null, msg.linkedTo, msg.linkedGroup ? "group" : null));
    relinkBar.replaceChildren(text, button(null, "Change", () => loadPicker(null)));
    relinkBar.hidden = false;
  } else {
    relinkBar.hidden = true;
    loadPicker(null);
  }
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !pickerBox.hidden) closePicker();
});

function connectPort() {
  port = chrome.runtime.connect({ name: "panel" });
  port.onMessage.addListener((msg) => {
    if (msg.type === "puzzle") {
      peeking = msg.peek && msg.puzzle ? { huntUid: msg.puzzle.hunt_uid, channelId: msg.puzzle.channel_id } : null;
      lastSnap = msg;
      renderCorrect();
      renderGrant(msg.grantSite ?? null); // the background decides, for opened and pressed pages alike
      setState(msg);
      renderPeek(msg.peek ?? null); // after setState: its button names the chat now shown
    } else if (msg.type === "link") {
      onLink(msg);
    } else if (msg.type === "unread") {
      onUnread(msg);
    } else if (msg.type === "reset") {
      // Dashboard origin changed or was revoked: drop history and composer, then ask afresh.
      peeking = null;
      lastSnap = null; // the old origin's page match: no "Not this puzzle?" for it
      renderCorrect();
      dropLink();
      onUnread({ huntUid: null, rows: [], undo: 0, peek: null });
      setState({ state: "loading" });
      askState();
    } else if (msg.type === "names") {
      if (currentPuzzle?.hunt_uid === msg.huntUid) {
        channelNames = { ...channelNames, ...msg.channelNames };
        renderLog();
      }
    } else if (msg.type === "socket") {
      const was = socketUp;
      socketUp = msg.connected;
      schedulePoll();
      if (!was && socketUp) loadMessages();
    } else if (msg.type === "event" && channelId && eventChannel(msg.event) === channelId) {
      messages = applyEvent(messages, msg.event);
      pendingEvents.push(msg.event);
      if (pendingEvents.length > 500) pendingEvents.shift();
      renderLog();
    }
  });
  port.onDisconnect.addListener(() => {
    port = null;
    socketUp = false;
    schedulePoll();
    setTimeout(() => {
      const keep = peeking; // a restarted worker forgot the peek: ask for it again
      const hunt = unreadMsg.huntUid; // ...and the list's hunt, which a non-puzzle tab cannot name
      connectPort();
      if (hunt) post({ type: "hunt", huntUid: hunt });
      askState();
      if (keep) post({ type: "peek", ...keep });
    }, 1000);
  });
}

// ---- "your copy is behind" (versions.json on the dashboard; once per release) ----

const updateBox = document.getElementById("update");
const DISMISSED_KEY = "dismissedUpdate";

async function checkForUpdate() {
  try {
    const origin = await getOrigin();
    const res = await fetch(origin + "/extension/versions.json", { cache: "no-store", credentials: "omit" });
    const info = res.ok ? await res.json() : null;
    const { [DISMISSED_KEY]: dismissed } = await chrome.storage.local.get(DISMISSED_KEY);
    renderUpdate(updateNotice(chrome.runtime.getManifest().version, info, dismissed ?? null));
  } catch {
    renderUpdate(null); // no access to the dashboard yet, or offline: say nothing
  }
}

function renderUpdate(notice) {
  updateBox.replaceChildren();
  updateBox.hidden = !notice;
  if (!notice) return;
  const text = el("span", "u-text");
  const what = notice.adds.map((v) => v.version + ": " + v.adds).join(" · ");
  text.append(el("b", null, "Update available: " + notice.latest), what ? " — " + what : "");
  text.append(el("span", "u-how", updateHowTo(!!globalThis.browser?.runtime)));
  const close = button(null, "×", () => {
    chrome.storage.local.set({ [DISMISSED_KEY]: notice.latest }).catch(() => {});
    renderUpdate(null);
  }, "Dismiss until the next release");
  updateBox.append(text, close);
}

checkForUpdate();
setInterval(checkForUpdate, 6 * 60 * 60 * 1000);

chrome.windows.getCurrent().then((w) => {
  windowId = w.id;
  connectPort();
  askState();
});
// The picker's tab loading or changing URL makes the request stale.
chrome.tabs.onUpdated.addListener((tabId, info) => {
  if (dropsLinkOnUpdate(linkReq, tabId, info)) dropLink();
});
// Only this window's tab switches: one elsewhere must not end this panel's peek.
chrome.tabs.onActivated.addListener((info) => {
  if (info.windowId === windowId) {
    if (dropRequestOnActivate(linkReq, info.tabId)) dropLink();
    askState();
  }
});
