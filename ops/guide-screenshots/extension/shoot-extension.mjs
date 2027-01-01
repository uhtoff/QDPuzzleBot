// Renders the REAL extension panel/options (extension/src) in headless Chromium with a fake
// `chrome` API and invented data. Usage: node ops/guide-screenshots/extension/shoot-extension.mjs [outDir]
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../../..");
const SRC = path.join(root, "extension/src");
const OUT = process.argv[2] || path.join(root, "docs/img/userguide");
const require = createRequire(import.meta.url);
// Playwright is not a project dependency: PW_PATH / CHROME_PATH as in ../README.md.
let pw;
try { pw = await import("playwright"); } catch {
  if (!process.env.PW_PATH) throw new Error("Playwright not found: set PW_PATH to a playwright module directory (see ../README.md)");
  pw = require(process.env.PW_PATH);
}
const chromium = pw.chromium || pw.default.chromium;
const EXE = process.env.CHROME_PATH;

const EXT = "https://ext.example";
const DASH = "https://quarantinedecrypters.com";
const HUNT = "hunt-midnight";
const SITE = "midnight-carnival.example";
const now = Date.now();
const iso = (minAgo) => new Date(now - minAgo * 60000).toISOString();
let sf = 1000000000000000000n;
const id = () => String(sf++);

// ---- invented people / puzzles ----
const people = { Mabel: "#c0507a", Juno: "#3d8bd0", Pip: "#e0922f", Rowan: "#4aa564", Otter: "#8a63c9", Sable: "#5b6b7a" };
const puzzles = [
  ["Cotton Candy Colours", "1001", "Midway", false, null],
  ["Guess Your Weight", "1002", "Midway", false, null],
  ["Duck Pond", "1003", "Midway", false, null],
  ["Ring Toss", "1004", "Midway", true, "HOOPLA"],
  ["Hall of Mirrors", "1005", "Funhouse", true, "REFLECTION"],
  ["The Two-Headed Coin", "1006", "Funhouse", false, null],
  ["Sword Swallower", "1007", "Big Top", false, null],
  ["Fortune Teller's Cards", "1008", "Big Top", false, null],
  ["Strongman's Bell", "1009", "Big Top", false, null],
];
const P = (name) => puzzles.find((p) => p[0] === name);
const puzzleObj = (name, extra = {}) => {
  const p = P(name);
  return { id: Number(p[1]), name, solved: p[3], solution: p[4], channel_id: "9" + p[1], discord_url: "https://discord.com/channels/1/9" + p[1], sheet_url: "https://docs.google.com/spreadsheets/d/carnival" + p[1] + "/edit", page_url: `https://${SITE}/puzzles/${name.toLowerCase().replace(/[^a-z]+/g, "-")}`, hunt_sheet_url: "https://docs.google.com/spreadsheets/d/carnivalhunt/edit#gid=0", hunt_uid: HUNT, hunt_archived: false, sheet_mode: null, hunt_chat: false, bridge_enabled: true, ...extra };
};

const msg = (author, content, minAgo, extra = {}) => ({ id: id(), kind: 0, author_name: author, author_avatar: `https://avatars.example/${author}.svg`, content, created_at: iso(minAgo), embeds: [], attachments: [], ...extra });
const history = [
  msg("Juno", "Found the sheet's colour column - each swatch is a sweet from the stall poster :tada:", 31),
  msg("Pip", "Nice! Reading the first letters of the flavours gives B-L-U-E-R... I think the order is by hue", 24),
  msg("Rowan", "The flavour list is on the carnival page https://midnight-carnival.example/puzzles/cotton-candy-colours - the pink one is clearly 'Rose'", 17),
  msg("Otter", "Juno: agree, sorting by hue puts Rose before Peach. Trying the ordering now", 11),
  msg("Mabel", "Great, I'll fill in the grid on the sheet and check the extraction :eyes:", 6),
  msg("Sable", "Heads up, Hall of Mirrors is solved, so we can stop checking the mirror-writing idea here", 2),
];
const duckPond = [
  msg("Pip", "Try the ones painted red first, they look like the odd ones out", 16),
  msg("Rowan", "Numbers to letters? 12 is L if A=1 :eyes:", 14),
  msg("Otter", "Each duck has a number on its base", 12),
];
const hubGeneral = [msg("Sable", "Lunch break everyone - back at 2", 40)];

const row = (name, unread, last, over = {}) => ({ channel_id: "9" + (P(name) || ["", "0000"])[1], kind: "puzzle", puzzle_id: Number((P(name) || ["", 0])[1]), name, rounds: [(P(name) || [0, 0, "Midway"])[2]], solved: false, solution: null, newly_solved: false, solved_at: null, solved_by: null, sheet_url: null, discord_url: null, unread, last, ...over });
const L = (a, c, m) => ({ id: id(), author_name: a, content: c, created_at: iso(m) });
const unreadRows = [
  row("Ring Toss", 0, L("Pip", "HOOPLA", 3), { solved: true, solution: "HOOPLA", newly_solved: true, solved_at: iso(2), solved_by: "Pip" }),
  { ...row("General", 4, L("Sable", "Anyone want to grab the next cluster of puzzles?", 4)), channel_id: "9000", kind: "general", puzzle_id: null, name: "General (hunt chat)", rounds: [] },
  row("Guess Your Weight", 3, L("Juno", "Weights are in the poster - ends in -ounce?", 7)),
  row("Duck Pond", 2, L("Otter", "Each duck has a number on its base", 12)),
];
const unreadMsg = { type: "unread", huntUid: HUNT, huntName: null, rows: unreadRows, totals: { puzzles: 4, messages: 9, solved: 1 }, undo: 0, peek: null };
const snapshot = (name, extra = {}) => ({ type: "puzzle", tabId: 7, puzzle: puzzleObj(name), channelNames: {}, state: "chat", peek: null, grantSite: null, pageMatch: null, ...extra });

const pickerPuzzles = puzzles.map((p, i) => ({ id: Number(p[1]), name: p[0], url: i === 3 ? `https://${SITE}/puzzles/ring-toss` : i === 2 ? `https://${SITE}/puzzles/duck-pond` : `https://${SITE}/puzzles/${p[0].toLowerCase().replace(/[^a-z]+/g, "-")}`, url_is_guess: !(i === 3 || i === 2), sheet_url: null, solved: p[3], score: p[0] === "Strongman's Bell" ? 1 : 0 }));
// `kind` is the kind of the group's target, as the dashboard sends it (bot/web/api.py): it colours the GROUP
// badge. The Midway and the Big Top are metas' groups in the carnival hunt; the Funhouse is a plain group.
const pickerGroups = [["Midway", 2, "meta"], ["Funhouse", 0, null], ["Big Top", 0, "meta"]].map(([name, score, kind], i) => ({ id: 50 + i, name, kind, url: name === "Funhouse" ? `https://${SITE}/funhouse` : "", solved: false, score }));
const pageMatch = { hunt: { uid: HUNT, name: "Midnight Carnival Hunt", team: "Quarantine Decrypters" }, candidates: [{ uid: HUNT, name: "Midnight Carnival Hunt", team: "Quarantine Decrypters" }], puzzles: pickerPuzzles, groups: pickerGroups };

// A key-matched page (not any puzzle's stored link) that shows Duck Pond's chat.
const duckKey = () => snapshot("Duck Pond", { pageMatch: { source: "key", url: `https://${SITE}/puzzles/duck-pond-photos`, title: "Duck Pond photos", huntUid: HUNT, matched: { kind: "puzzle", puzzle_id: 1003 }, offerPicker: false } });
// ---- shots ----
const common = { origin: DASH, version: "1.5.0", openList: true, origins: [DASH + "/*", `https://*.${SITE}/*`, "https://docs.google.com/spreadsheets/*"] };
const shots = {
  "20-panel-chat": { cfg: common, panel: true, send: [snapshot("Cotton Candy Colours"), unreadMsg] },
  "21-panel-link-page": {
    cfg: { ...common, origins: [DASH + "/*", "https://docs.google.com/spreadsheets/*"], openList: false },
    panel: true,
    send: [{ type: "puzzle", tabId: 7, puzzle: null, channelNames: {}, state: "not_puzzle" },
      { type: "link", kind: "press", tabId: 7, windowId: 1, url: `https://${SITE}/midway`, title: "The Midway", linkUrl: null, hintUid: HUNT, granted: false, matched: { kind: "none" }, grantSite: null }],
  },
  "22-panel-not-this-puzzle": { cfg: common, panel: true, send: [duckKey()], vp: { width: 400, height: 330 } },
  "22b-panel-not-this-puzzle-picker": {
    cfg: common, panel: true, send: [duckKey()],
    after: async (page) => { await page.click("#correct button"); await page.waitForSelector("#picker .p-item"); },
  },
  "22c-panel-remove-link": {
    cfg: common, panel: true,
    send: [snapshot("Duck Pond", { pageMatch: { source: "exact", url: `https://${SITE}/puzzles/duck-pond`, title: "Duck Pond", huntUid: HUNT, matched: { kind: "exact", puzzle_id: 1003 }, offerPicker: false } })],
    after: async (page) => { await page.click("#correct button"); await page.waitForSelector("#picker .p-item"); },
  },
  "23-panel-allow-site": { cfg: { ...common, openList: false, origins: [DASH + "/*", "https://docs.google.com/spreadsheets/*"] }, panel: true, send: [snapshot("Cotton Candy Colours", { grantSite: SITE }), { ...unreadMsg, rows: [] }], vp: { width: 400, height: 560 } },
  "25-panel-peek": {
    cfg: common, panel: true,
    send: [snapshot("Cotton Candy Colours"), unreadMsg],
    after: async (page, h) => {
      await h.send({ ...snapshot("Duck Pond", { peek: { name: "Cotton Candy Colours", unread: 2 } }) });
      await h.send({ ...unreadMsg, rows: unreadRows.filter((r) => r.name !== "Duck Pond"), totals: { puzzles: 3, messages: 7, solved: 1 }, peek: { name: "Cotton Candy Colours", unread: 2 } });
    },
  },
  "26-panel-update": { cfg: { ...common, version: "1.4.0", openList: false }, panel: true, send: [snapshot("Cotton Candy Colours")], vp: { width: 400, height: 420 } },
  "24-extension-options": { cfg: { ...common, origins: [DASH + "/*", `https://*.${SITE}/*`, "https://docs.google.com/spreadsheets/*"], perms: ["notifications"], notify: true }, options: true, vp: { width: 720, height: 620 } },
};

const initScript = (cfg) => {
  const store = { local: { unreadListOpen: !!cfg.openList }, sync: { dashboardOrigin: cfg.origin, notifySolves: !!cfg.notify, notifyMessages: false }, session: {} };
  const area = (s) => ({
    get: async (k) => { if (k == null) return { ...s }; if (typeof k === "string") return k in s ? { [k]: s[k] } : {}; if (Array.isArray(k)) return Object.fromEntries(k.filter((x) => x in s).map((x) => [x, s[x]])); return { ...k, ...Object.fromEntries(Object.keys(k).filter((x) => x in s).map((x) => [x, s[x]])) }; },
    set: async (o) => { Object.assign(s, o); }, remove: async () => {},
  });
  const ev = () => ({ addListener() {}, removeListener() {} });
  window.__ports = [];
  window.__posted = [];
  window.__send = (m) => window.__ports.forEach((p) => p.l.forEach((f) => f(JSON.parse(JSON.stringify(m)))));
  const has = (q) => (q.origins || []).every((o) => cfg.origins.includes(o)) && (q.permissions || []).every((x) => (cfg.perms || []).includes(x));
  window.chrome = {
    runtime: {
      connect: () => { const p = { l: [], onMessage: { addListener(f) { p.l.push(f); } }, onDisconnect: { addListener() {} }, postMessage: (m) => window.__posted.push(m) }; window.__ports.push(p); return p; },
      sendMessage: async () => ({}), getManifest: () => ({ version: cfg.version }), onMessage: ev(),
    },
    storage: { local: area(store.local), sync: area(store.sync), session: area(store.session), onChanged: ev() },
    permissions: { contains: async (q) => has(q), getAll: async () => ({ origins: cfg.origins, permissions: cfg.perms || [] }), request: async () => true, remove: async () => true, onAdded: ev(), onRemoved: ev() },
    tabs: { get: async () => ({ id: 7 }), onUpdated: ev(), onActivated: ev(), query: async () => [] },
    windows: { getCurrent: async () => ({ id: 1 }) },
    i18n: { getMessage: () => "" },
  };
};

const avatarSvg = (name) => {
  const c = people[name] || "#888";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="${c}"/><text x="32" y="43" font-size="32" font-family="sans-serif" fill="#fff" text-anchor="middle">${name[0]}</text></svg>`;
};
const json = (route, body, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
const mime = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml", ".json": "application/json" };

const browser = await chromium.launch(EXE ? { executablePath: EXE } : {});
fs.mkdirSync(OUT, { recursive: true });
const only = process.argv[3];
for (const [name, shot] of Object.entries(shots)) {
  if (only && only !== name) continue;
  const vp = shot.vp || { width: 400, height: 760 };
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.log(name, "PAGEERROR", e.message));
  await page.addInitScript(initScript, shot.cfg);
  await page.route("**/*", async (route) => {
    const u = new URL(route.request().url());
    if (u.origin === EXT) {
      const f = path.join(SRC, u.pathname);
      if (!f.startsWith(SRC) || !fs.existsSync(f)) return route.fulfill({ status: 404, body: "" });
      return route.fulfill({ status: 200, contentType: mime[path.extname(f)] || "text/plain", body: fs.readFileSync(f) });
    }
    if (u.origin === "https://avatars.example") return route.fulfill({ status: 200, contentType: "image/svg+xml", body: avatarSvg(path.basename(u.pathname, ".svg")) });
    if (u.origin === DASH) {
      const p = u.pathname;
      if (p === "/extension/versions.json") return json(route, { latest: "1.5.0", versions: [{ version: "1.5.0", adds: "chat on every page of a puzzle on hunt sites you allow, setting a puzzle's link from its page (toolbar button, keyboard shortcut or right-click), and \"Not this puzzle?\" to fix a page shown with the wrong chat" }] });
      if (p.startsWith("/api/channels/") && p.endsWith("/messages")) return json(route, { messages: p.includes("9000") ? hubGeneral : p.includes("91003") ? duckPond : history });
      if (p === "/api/page-match") return json(route, pageMatch);
      if (p === "/api/page-keys") return json(route, { hunts: [{ uid: HUNT, name: "Midnight Carnival Hunt", team: "Quarantine Decrypters", sites: [SITE] }, { uid: "hunt-lantern", name: "Lantern Festival Hunt", team: "Quarantine Decrypters", sites: ["lantern-festival.example"] }] });
      if (p === "/api/extension/csrf") return json(route, { csrf: "x" });
      return json(route, {}, 404);
    }
    return route.abort();
  });
  const h = { send: (m) => page.evaluate((x) => window.__send(x), m) };
  if (shot.panel) {
    await page.goto(EXT + "/panel.html");
    await page.waitForFunction(() => window.__ports.length > 0);
    for (const m of shot.send) { await h.send(m); await page.waitForTimeout(400); }
    if (shot.after) await shot.after(page, h);
  } else {
    await page.goto(EXT + "/options.html");
  }
  await page.waitForTimeout(1200);
  await page.evaluate(() => document.activeElement?.blur?.());
  await page.screenshot({ path: path.join(OUT, name + ".png") });
  console.log("wrote", name);
  await ctx.close();
}
await browser.close();
