// Screenshots of the real dashboard SPA against a mocked API, for the user guide.
//   node ops/guide-screenshots/shoot.mjs [--only 03,05] [--dist <built SPA dir>]
// See README.md. Env: PW_PATH (playwright module dir), CHROME_PATH, DIST, OUT.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import { buildFixtures, ORIGIN, HUNT_UID, GUILD_ID, FIXED_NOW } from "./fixtures.mjs";
import * as A from "./assets.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "../..");
const arg = (name, dflt) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > -1 ? process.argv[i + 1] : dflt;
};
const DIST = path.resolve(arg("dist", process.env.DIST ?? path.join(repo, "frontend/dist")));
const OUT = path.resolve(process.env.OUT ?? path.join(repo, "docs/img/userguide"));
const only = (arg("only", "") || "").split(",").filter(Boolean);
// Playwright is not a project dependency. `import("playwright")` works where it is installed;
// otherwise point PW_PATH at a playwright module directory, and CHROME_PATH at a Chromium
// binary if that copy's own browser is not downloaded.
const PW = process.env.PW_PATH;
const CHROME = process.env.CHROME_PATH;

let chromium;
try { ({ chromium } = await import("playwright")); }
catch {
  if (!PW) throw new Error("Playwright not found: set PW_PATH to a playwright module directory (see README.md)");
  ({ chromium } = await import(pathToFileURL(path.join(PW, "index.mjs")).href));
}

const fx = buildFixtures();
// The carnival is a files hunt: every puzzle is in a file of its own, so the drawer shows where
// its sheet is and offers the move into a group's file (as frontend/e2e/fakeApi.ts does).
for (const g of fx.detail.board) for (const p of g.puzzles) p.sheet_file = { kind: "own", file_id: `file-${p.id}`, groups: [] };
const browser = await chromium.launch(CHROME ? { executablePath: CHROME } : {});

// ---- generated pictures -> PNG ---------------------------------------------
const media = new Map(); // id -> { buf, w, h }
async function renderSvg(id, { svg, w, h }) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  const pg = await ctx.newPage();
  await pg.setContent(`<body style="margin:0">${svg}</body>`);
  const buf = await pg.screenshot({ type: "png" });
  await ctx.close();
  media.set(id, { buf, w, h });
}
const MEDIA = { grid: 1, sugar: 2, letters: 3, map: 4, sheet: 5, mark: 6, overlayBg: 7, overlayFg: 8, board: 9 };
await renderSvg(MEDIA.grid, A.colourGridSvg());
await renderSvg(MEDIA.sugar, A.spunSugarSvg());
await renderSvg(MEDIA.letters, A.letterGridSvg());
await renderSvg(MEDIA.map, A.carnivalMapSvg());
await renderSvg(MEDIA.sheet, A.bigSheetSvg());
await renderSvg(MEDIA.mark, A.carnivalMapSvg(900, 600));
await renderSvg(MEDIA.overlayBg, A.carnivalMapSvg(900, 600));
await renderSvg(MEDIA.overlayFg, A.letterGridSvg(900, 600));
await renderSvg(MEDIA.board, { w: 900, h: 600, svg: '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="600"><rect width="900" height="600" fill="#dee2e6"/></svg>' });

// ---- the mocked API --------------------------------------------------------
const unmocked = new Set();
const consoleErrors = [];
const json = (body, status = 200) => ({ status, contentType: "application/json", body: JSON.stringify(body) });

function chatFor(channelId) {
  const t = (m) => fx.iso(m * 60 * 1000);
  const av = (n) => `${ORIGIN}/api/avatars/${n.toLowerCase()}.svg`;
  const msg = (i, who, minsAgo, content, extra = {}) => ({
    id: String(1000 + i), author_id: String(2000 + who.length), author_name: who, author_avatar: av(who), kind: 0,
    content, embeds: [], reference_id: null, created_at: t(minsAgo), edited_at: null, attachments: [], ...extra,
  });
  return [
    msg(1, "Juno", 41, "ok the grid is 6x6, every row has all six colours"),
    msg(2, "Pip", 38, "the tick on the title page means start bottom-left, not top-left"),
    msg(3, "Mabel", 36, "that explains why row 2 kept contradicting itself"),
    msg(4, "Rowan", 30, "numbers in the cells are the order the stalls open, I think", { reference_id: "1001" }),
    msg(5, "Pip", 12, "got the first two rows locked in. pink, orange, yellow, green, blue, purple"),
    msg(6, "Juno", 5, "great, adding the sheet formulas now. who has the price board photo?"),
    msg(7, "Mabel", 2, "uploaded it to the puzzle images, check the drawer"),
  ];
}

function route(fxState, req, method, url) {
  const p = url.pathname;
  const puzzleById = (id) => fx.puzzles.find((x) => x.id === id);
  let m;
  if (p === "/api/auth/site") return json({ name: "Puzzbot", test_instance: false, contact: "" });
  if (p === "/api/auth/me") return fxState.loggedOut ? json({ error: "auth_required" }, 401) : json({ authenticated: true, user: fx.me });
  if (p === "/api/hunts" && method === "GET") return json(fx.hunts);
  if ((m = p.match(/^\/api\/hunts\/([^/]+)$/)) && method === "GET") {
    if (m[1] === HUNT_UID) return json(fxState.detail ?? fx.detail);
    return json({ error: "not_found" }, 404);
  }
  if (p === "/api/guilds") return json({ guilds: fx.guilds });
  if (p === "/api/evidence") return json(fxState.evidence ?? []);
  if (/^\/api\/hunts\/[^/]+\/canvases$/.test(p)) return json({ canvases: fxState.canvases ?? [] });
  if ((m = p.match(/^\/api\/puzzles\/(\d+)\/images$/))) return json(fxState.images?.[+m[1]] ?? []);
  if ((m = p.match(/^\/api\/media\/(\d+)$/))) {
    const md = media.get(+m[1]);
    return md ? { status: 200, contentType: "image/png", body: md.buf } : json({ error: "not_found" }, 404);
  }
  if ((m = p.match(/^\/api\/media\/(\d+)\/info$/))) return json({ id: +m[1], caption: fxState.captions?.[+m[1]] ?? null });
  if ((m = p.match(/^\/api\/media\/(\d+)\/markup$/))) return json(fxState.marks?.[+m[1]] ?? []);
  if ((m = p.match(/^\/api\/channels\/(\d+)\/messages$/))) return json({ messages: fxState.chat?.[m[1]] ?? chatFor(m[1]) });
  if ((m = p.match(/^\/api\/avatars\/(\w+)\.svg$/))) {
    const name = m[1][0].toUpperCase() + m[1].slice(1);
    return { status: 200, contentType: "image/svg+xml", body: A.avatarSvg(name, fx.avatarColours[name] ?? "#868e96") };
  }
  if ((m = p.match(/^\/api\/rollups\/(\d+)\/answers$/))) return json({ mode: "round", answers: [] });
  if (fxState.extra) { const r = fxState.extra(p, method, url, req); if (r) return r; }
  if (method !== "GET") { unmocked.add(`${method} ${p} (answered {ok:true})`); return json({ ok: true }); }
  unmocked.add(`${method} ${p}`);
  return json({ error: "not_mocked" }, 404);
}

// ---- page helper -----------------------------------------------------------
async function openPage(urlPath, { w = 1200, h = 780, scale = 2, loggedOut = false, storage = {}, state = {}, extension = true } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: scale, locale: "en-GB", timezoneId: "Europe/London" });
  await ctx.addInitScript((entries) => {
    try { for (const [k, v] of Object.entries(entries)) localStorage.setItem(k, v); } catch { /* ignore */ }
  }, { [`puzzbot.boardView.${HUNT_UID}`]: "board", ...storage });   // By group unless a shot picks a tab
  // What the Puzzle Chat content script (extension/src/dashboard.js) sets before the SPA mounts.
  // The CURRENT release (extension/manifest.json), so no "Puzzle Chat x.y.z is available"
  // banner sits on top of every picture and moves each time a version comes out.
  if (extension) await ctx.addInitScript((version) => {
    const set = () => {
      const d = document.documentElement.dataset;
      d.puzzbotExtension = "1";
      d.puzzbotActions = "work openPuzzle openPage openRound closeSolved";
      d.puzzbotVersion = version;
    };
    if (document.documentElement) set(); else document.addEventListener("DOMContentLoaded", set);
  }, EXTENSION_VERSION);
  const fxState = { loggedOut, ...state };
  await ctx.route("**/*", async (r) => {
    const req = r.request();
    const url = new URL(req.url());
    if (url.origin !== ORIGIN) return r.abort();
    if (url.pathname.startsWith("/api/")) return r.fulfill(route(fxState, req, req.method(), url));
    let file = path.join(DIST, url.pathname);
    if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(DIST, "index.html");
    return r.fulfill({ path: file });
  });
  const page = await ctx.newPage();
  await page.clock.setFixedTime(FIXED_NOW);
  await page.routeWebSocket(/\/api\/ws\/activity/, () => { /* accepted, silent */ });
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(`${urlPath}: ${m.text()}`); });
  page.on("pageerror", (e) => consoleErrors.push(`${urlPath}: pageerror ${e.message}`));
  await page.goto(ORIGIN + urlPath);
  return { page, ctx, state: fxState };
}

const results = [];
async function save(page, name, { clip, locator, pad = 16, full = false } = {}) {
  const file = path.join(OUT, name);
  let opts = { path: file, type: "png" };
  if (locator) {
    const box = await locator.boundingBox();
    const vp = page.viewportSize();
    const x = Math.max(0, box.x - pad), y = Math.max(0, box.y - pad);
    clip = { x, y, width: Math.min(vp.width - x, box.width + 2 * pad), height: Math.min(vp.height - y, box.height + 2 * pad) };
  }
  if (clip) opts.clip = clip;
  if (full) opts.fullPage = true;
  // The dashboard's own fonts load from the built SPA: wait, or a picture catches the fallback face.
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(400);
  await page.screenshot(opts);
  try { execFileSync("optipng", ["-o2", "-quiet", file]); } catch { /* optional */ }
  const kb = Math.round(fs.statSync(file).size / 1024);
  results.push(`${name}: ${kb} KB`);
  console.log(`saved ${name} (${kb} KB)`);
}
const EXTENSION_VERSION = JSON.parse(fs.readFileSync(
  new URL("../../extension/manifest.json", import.meta.url), "utf8")).version;
const wanted = (id) => only.length === 0 || only.includes(id);
const waitBoard = async (page) => { await page.getByText("Midnight Carnival Hunt").first().waitFor(); await page.waitForTimeout(500); };

// ---- shots -----------------------------------------------------------------
const shots = {};
const clone = (o) => JSON.parse(JSON.stringify(o));
const collapseKey = `puzzbot.boardCollapse.${HUNT_UID}`;


shots["01"] = async () => {
  const { page, ctx } = await openPage("/", { loggedOut: true, h: 640 });
  await page.getByText("Log in with Discord").waitFor();
  await save(page, "01-login.png");
  await ctx.close();
};

shots["02"] = async () => {
  const { page, ctx } = await openPage("/", { h: 560 });
  await page.getByText("Midnight Carnival Hunt").first().waitFor();
  await page.getByRole("button", { name: /Quarantine Decrypters/ }).last().click();
  await page.getByText("Winter Puzzle Fair").waitFor();
  await save(page, "02-hunt-list.png");
  await ctx.close();
};

shots["03"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1040, storage: { [collapseKey]: JSON.stringify({ opened: [], closed: ["13", "14", "0", "-1"] }) } });
  await waitBoard(page);
  await save(page, "03-board-by-group.png");
  await ctx.close();
};

const rowOf = (page, name) => page.locator("tr", { hasText: name }).first();

shots["04"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000 });
  await waitBoard(page);
  await page.locator(".hunt-view-tabs").getByText("All puzzles", { exact: true }).click();
  await page.waitForTimeout(600);
  await scrollToTabs(page);
  await save(page, "04-all-puzzles.png");
  await ctx.close();
};

const drawerImages = {
  3: [
    { id: 1, media_id: MEDIA.grid, media_url: "/api/media/1", source_region_id: null, position: 0, caption: "The colour grid as printed" },
    { id: 2, media_id: MEDIA.sugar, media_url: "/api/media/2", source_region_id: null, position: 1, caption: "Stall price board" },
  ],
};
shots["05"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, state: { images: drawerImages, captions: { 1: "The colour grid as printed", 2: "Stall price board" } } });
  await waitBoard(page);
  await rowOf(page, "Cotton Candy Colours").getByLabel("Notes").click();
  await page.waitForTimeout(800);
  await save(page, "05-puzzle-drawer.png");
  await ctx.close();
};

shots["13"] = async () => {
  const d = clone(fx.detail);
  const fixCoin = (p) => {
    if (p.id !== 9) return;
    p.solved = false; p.solution = null; p.status = "partially solved"; p.solve_time = null;
    p.answers = p.answers.slice(0, 1);
  };
  d.board.forEach((g) => g.puzzles.forEach(fixCoin));
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 900, state: { detail: d } });
  await waitBoard(page);
  await rowOf(page, "The Two-Headed Coin").getByLabel("Solve").click();
  const dlg = page.getByRole("dialog");
  await dlg.waitFor();
  await dlg.getByLabel("Answer", { exact: true }).fill("TAILS");
  await dlg.getByText("Advanced", { exact: true }).click();
  await page.waitForTimeout(500);
  await save(page, "13-solve-window.png", { locator: dlg, pad: 30 });
  await ctx.close();
};

shots["09"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 900 });
  await waitBoard(page);
  await page.getByRole("button", { name: "New puzzle" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Puzzle name").fill("Calliope Organ");
  await dlg.getByLabel("Meta").click();
  await page.waitForTimeout(500);
  const box = await dlg.boundingBox();
  await save(page, "09-new-puzzle-modal.png", { clip: { x: box.x - 30, y: box.y - 30, width: box.width + 60, height: box.height + 190 } });
  await ctx.close();
};

shots["10"] = async () => {
  const storage = { [collapseKey]: JSON.stringify({ opened: [], closed: ["11", "0", "-1"] }) };
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, storage });
  await waitBoard(page);
  await rowOf(page, "Fortune Teller's Cards").click();
  await page.waitForTimeout(600);
  await scrollToTabs(page);
  await save(page, "10-minimeta-board.png");
  await ctx.close();
};

// Fortune Teller's Cards (31) with a list of given answers, some sorted onto its minis:
// [answer, the minis it is on, feeds nothing]. Minis: The Tower 311 ... The Hermit 315.
const GIVEN = [
  ["SEVEN SWORDS", []], ["CHARIOT", [311]], ["LIGHTNING", [311, 313]], ["FALLING STONE", [311]],
  ["CRESCENT", [312]], ["TIDE", [312, 314]], ["LANTERN", []], ["NORTH", [313]], ["FORTUNE", [314]],
  ["HOURGLASS", [], true], ["STAFF OF THE HERMIT", []], ["SPOKE", []], ["CANDLE", [315]], ["WISHING WELL", []],
];
const GIVEN_EXPECTED = { 311: [3, true], 312: [4, false], 313: [4, true], 314: [null, true], 315: [null, true] };
function withGivenAnswers() {
  const d = clone(fx.detail);
  d.board.forEach((g) => g.puzzles.forEach((p) => {
    if (p.id !== 31) return;
    p.given_answers = GIVEN.map(([answer, placed_on, fn], i) => (
      { id: 2000 + i, answer, position: i + 1, feeds_nothing: !!fn, placed_on: [...placed_on] }));
    p.sheets = [...(p.sheets ?? []), { id: 520, name: "Matching", page_id: "77",
      url: "https://docs.google.com/spreadsheets/d/carnival-31/edit#gid=77", manual: false, matching: true }];
    for (const m of p.mini_puzzles) [m.given_expected, m.given_expected_confirmed] = GIVEN_EXPECTED[m.id];
  }));
  return d;
}
async function openFortuneDrawer(page) {
  await waitBoard(page);
  await rowOf(page, "Fortune Teller's Cards").getByLabel("Notes").click();
  const drawer = page.getByRole("dialog").filter({ hasText: "Fortune Teller's Cards" }).first();
  await drawer.waitFor();
  await page.waitForTimeout(500);
  return drawer;
}

shots["10b"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1100, state: { detail: withGivenAnswers() } });
  const drawer = await openFortuneDrawer(page);
  const button = drawer.getByRole("button", { name: "Sort onto minis" });
  await button.scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  // The section: from its "Given answers (14)" divider to the buttons under the chips.
  const top = await drawer.getByText(/^Given answers \(\d+\)$/).first().boundingBox();
  const bottom = await button.boundingBox();
  const side = await drawer.boundingBox();
  await save(page, "10b-given-answers.png", { clip: {
    x: side.x, y: top.y - 14, width: side.width, height: bottom.y + bottom.height + 16 - (top.y - 14) } });
  await ctx.close();
};

shots["10c"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { w: 1280, h: 900, state: { detail: withGivenAnswers() } });
  const drawer = await openFortuneDrawer(page);
  await drawer.getByRole("button", { name: "Sort onto minis" }).click();
  const dlg = page.getByRole("dialog", { name: /^Matching: / });
  await dlg.waitFor();
  await page.getByTestId("given-matching-panel").waitFor();
  await dlg.getByText("All", { exact: true }).click();
  // An answer selected: the minis it can go on are offered, and the hint says what a tap does.
  await page.getByTestId("given-answers-table").getByRole("button", { name: /LANTERN/ }).first().click();
  await page.waitForTimeout(500);
  await save(page, "10c-given-sorting.png", { locator: dlg, pad: 20 });
  await ctx.close();
};

/** Scroll so the view bar sits just below the app header, with nothing clipped above it. */
async function scrollToTabs(page, sel = ".hunt-view-tabs") {
  await page.evaluate((sel) => {
    document.body.style.paddingBottom = "1600px"; // lets short pages scroll far enough (blank, off-frame)
    const bar = document.querySelector(sel);
    const header = document.querySelector("header");
    const hh = header ? header.getBoundingClientRect().height : 60;
    const el = [...document.querySelectorAll(sel)].find((e) => e.offsetParent !== null) ?? bar;
    window.scrollTo(0, window.scrollY + el.getBoundingClientRect().top - hh - 14);
  }, sel);
  await page.waitForTimeout(300);
}
const tab = (page, label) => page.locator(".hunt-view-tabs").getByText(label, { exact: true }).click();

const clueItems = () => {
  const it = (id, src, srcId, tgt, tgtId, note, media, ago) => ({
    id, source_puzzle_id: srcId, source_puzzle_name: src, source_sheet_id: null, source_sheet_name: null,
    source_region_id: null, source_region_name: null, target_puzzle_id: tgtId, target_puzzle_name: tgt,
    note, media_id: media, media_url: media ? `/api/media/${media}` : null, created_at: fx.ago(ago),
  });
  return [
    it(1, "Hall of Mirrors", 2, "The Ringmaster's Secret", 104, "Every mirror in the picture is **reversed** - the clue phrase reads backwards.", null, 150),
    it(2, "Ticket Booth", 41, "The Ringmaster's Secret", 104, "The stub grid has one circled letter per row: D U C K ... looks like a theme word.", MEDIA.letters, 110),
    it(3, "Sword Swallower", 32, null, null, "Map legend colours match the tent colours on the grounds map.", MEDIA.map, 62),
    it(4, "Duck Pond", 5, "Sideshow Alley", 103, "The ducks are numbered 1-9, but only 7 are labelled. Probably a missing-letters thing.", null, 35),
    it(5, "Lost Property", 42, "The Midway", 101, "Found a *second* stub in the lost property box with the same typeface.", MEDIA.letters, 12),
  ];
};

shots["06"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, state: { evidence: clueItems() } });
  await waitBoard(page);
  await tab(page, "Evidence");
  await page.waitForTimeout(900);
  await scrollToTabs(page);
  await save(page, "06-evidence.png");
  await ctx.close();
};

shots["07"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 900, storage: { "puzzbot.matchingOpen": "0" } });
  await waitBoard(page);
  await tab(page, "Arrange");
  await page.waitForTimeout(900);
  await scrollToTabs(page);
  await save(page, "07-arrange.png");
  await ctx.close();
};

shots["14"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, storage: { "puzzbot.matchingOpen": "1" } });
  await waitBoard(page);
  await tab(page, "Arrange");
  await page.waitForTimeout(900);
  await page.getByText("All", { exact: true }).first().click();
  await page.waitForTimeout(500);
  await scrollToTabs(page);
  await save(page, "14-matching.png");
  await ctx.close();
};

// A row selected: the metas it is already on show red (tap to take it off), the others green.
shots["14b"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, storage: { "puzzbot.matchingOpen": "1" } });
  await waitBoard(page);
  await tab(page, "Arrange");
  await page.waitForTimeout(900);
  await page.getByText("All", { exact: true }).first().click();
  await page.waitForTimeout(500);
  await page.getByTestId("matching-panel").locator("tr", { hasText: "TAILS" }).first().click();
  await page.waitForTimeout(500);
  await scrollToTabs(page);
  await save(page, "14b-matching-selected.png");
  await ctx.close();
};

// Fill mode: a meta tapped first; the answers already on it show red.
shots["14c"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, storage: { "puzzbot.matchingOpen": "1" } });
  await waitBoard(page);
  await tab(page, "Arrange");
  await page.waitForTimeout(900);
  await page.getByText("All", { exact: true }).first().click();
  await page.waitForTimeout(500);
  await page.getByTestId("matching-panel").locator("tr", { hasText: "The Midway" }).filter({ hasNotText: "TAILS" }).filter({ hasText: "8" }).first().click();
  await page.waitForTimeout(500);
  await scrollToTabs(page);
  await save(page, "14c-matching-fill.png");
  await ctx.close();
};

shots["08"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000 });
  await waitBoard(page);
  await tab(page, "Manage");
  await page.waitForTimeout(900);
  await save(page, "08-manage.png", { full: true });
  await ctx.close();
};

shots["15"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { w: 390, h: 1500, extension: false, storage: { [collapseKey]: JSON.stringify({ opened: [], closed: ["13", "14"] }) } });
  await waitBoard(page);
  // From the top: the phone's own header (Login, New, Filter and sort) is part of the picture.
  await save(page, "15-board-phone.png");
  await ctx.close();
};

shots["19"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1100 });
  await waitBoard(page);
  await rowOf(page, "Cotton Candy Colours").getByLabel("Chat").click();
  await page.getByRole("dialog").waitFor();
  await page.waitForTimeout(700);
  await save(page, "19-chat-viewer.png", { locator: page.getByRole("dialog"), pad: 24 });
  await ctx.close();
};

shots["18"] = async () => {
  const setup = {
    template_problems: [], already_set_up: null, existing: null, hunt_uid: null,
    hubs: [{ id: "100000000000000099", name: "Quarantine Decrypters HQ",
      roles: [{ id: "r1", name: "Team Lantern" }, { id: "r2", name: "Team Kettle" }],
      multi_team_hunts: [{ id: 1, name: "Midnight Carnival Hunt", team_count: 3, url: "https://midnight-carnival.example", start_timestamp: null }] }],
  };
  const extra = (p) => (p === `/api/guilds/${GUILD_ID}/setup` ? json(setup) : null);
  const { page, ctx } = await openPage(`/guilds/${GUILD_ID}/setup`, { h: 760, state: { extra } });
  await page.getByText("Set up this server").waitFor();
  const pick = async (label, option) => {
    await page.getByRole("textbox", { name: label, exact: true }).click();
    await page.getByRole("option", { name: option }).click();
  };
  await pick("Hub", "Quarantine Decrypters HQ");
  await pick("Hub role", "Team Lantern");
  await page.getByLabel("Hunt name").fill("Midnight Carnival Hunt");
  await page.getByLabel("Hunt website").fill("https://midnight-carnival.example");
  await page.waitForTimeout(500);
  await save(page, "18-server-setup.png");
  await ctx.close();
};

const sheetCanvas = () => ({
  id: 1, name: "Stall price board sheet", note: "Screenshot of the shared sheet", media_id: MEDIA.sheet,
  width: 1600, height: 1000, tile_status: "none", tile_levels: 0,
  regions: [
    { id: 1, shape: { type: "rect", points: [[0.02, 0.1], [0.34, 0.4]] }, label: "Ring Toss", note: null, puzzle_id: 1, role: "locates" },
    { id: 2, shape: { type: "rect", points: [[0.38, 0.12], [0.66, 0.5]] }, label: "Cotton Candy Colours", note: null, puzzle_id: 3, role: "locates" },
    { id: 3, shape: { type: "rect", points: [[0.7, 0.2], [0.97, 0.45]] }, label: "Guess Your Weight", note: null, puzzle_id: 4, role: "informs" },
    { id: 4, shape: { type: "rect", points: [[0.1, 0.58], [0.5, 0.92]] }, label: "Strongman's Bell", note: null, puzzle_id: 6, role: "locates" },
  ],
});
shots["11"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 1000, state: { canvases: [sheetCanvas()] } });
  await waitBoard(page);
  await tab(page, "Canvas");
  await page.waitForTimeout(1200);
  await scrollToTabs(page);
  await save(page, "11-canvas.png");
  await ctx.close();
};

const marks = () => {
  const style = (colour, o = {}) => ({ colour, width: 0.005, opacity: 1, arrow: false, ...o });
  return [
    { id: 1, media_id: MEDIA.grid, kind: "pen", shape: { points: [[0.2, 0.2], [0.26, 0.3], [0.33, 0.22], [0.4, 0.33], [0.47, 0.2]] }, style: style("#e03131"), text: null },
    { id: 2, media_id: MEDIA.grid, kind: "line", shape: { points: [[0.8, 0.2], [0.62, 0.38]] }, style: style("#1971c2", { arrow: true }), text: null },
    { id: 3, media_id: MEDIA.grid, kind: "text", shape: { points: [[0.66, 0.12]], size: 0.05 }, style: style("#1971c2"), text: "start here" },
    { id: 4, media_id: MEDIA.grid, kind: "stamp", shape: { points: [[0.16, 0.78]], size: 0.09, symbol: "star" }, style: style("#f08c00"), text: null },
  ];
};
shots["12"] = async () => {
  const state = { images: drawerImages, marks: { [MEDIA.grid]: marks() } };
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}?puzzle=3`, { h: 900, state });
  await page.getByText("Cotton Candy Colours").first().waitFor();
  await page.waitForTimeout(800);
  await page.getByTitle("Mark up").first().click();
  await page.waitForTimeout(1200);
  await page.getByRole("button", { name: "Fit" }).click();
  await page.waitForTimeout(600);
  if (process.env.DEBUG) console.log(await page.evaluate(() => { return JSON.stringify([...document.querySelectorAll("img")].map((i) => { const r = i.getBoundingClientRect(); return [i.src.slice(-14), i.naturalWidth, Math.round(r.width), Math.round(r.height), i.parentElement.parentElement.style.transform]; })); }));
  await save(page, "12-markup.png");
  await ctx.close();
};

// 27: a jigsaw board (a plain grey picture) in mark-up with four pieces, one selected.
shots["27"] = async () => {
  const piece = (id, media, cx, cy, w, ar, rot = 0, locked = false) =>
    ({ id, media_id: MEDIA.board, kind: "piece", shape: { points: [[cx, cy]], media, w, ar, rot, locked }, style: {}, text: null });
  const pieces = [
    piece(1, MEDIA.grid, 0.27, 0.32, 0.30, 0.75, -4),
    piece(2, MEDIA.sugar, 0.68, 0.27, 0.28, 0.6, 3, true),
    piece(3, MEDIA.letters, 0.30, 0.74, 0.26, 0.75, 2),
    piece(4, MEDIA.map, 0.70, 0.70, 0.30, 0.667, -2),
  ];
  const imgs = { 3: [
    { id: 1, media_id: MEDIA.grid, media_url: "/api/media/1", source_region_id: null, position: 0, caption: "The colour grid as printed" },
    { id: 3, media_id: MEDIA.board, media_url: "/api/media/9", source_region_id: null, position: 1, caption: "Jigsaw" },
  ] };
  const state = { images: imgs, captions: { 1: "The colour grid as printed", 9: "Jigsaw" }, marks: { [MEDIA.board]: pieces } };
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}?puzzle=3`, { h: 900, state });
  await page.getByText("Cotton Candy Colours").first().waitFor();
  await page.waitForTimeout(800);
  await page.getByTitle("Mark up").nth(1).click();
  await page.waitForTimeout(1200);
  await page.getByRole("button", { name: "Fit" }).click();
  await page.getByRole("button", { name: "Move", exact: true }).last().click();
  await page.waitForTimeout(600);
  await page.mouse.move(745, 608);
  await page.mouse.down();
  await page.mouse.up();
  await page.waitForTimeout(800);
  await save(page, "27-jigsaw-board.png");
  await ctx.close();
};

shots["17"] = async () => {
  const imgs = { 3: [
    { id: 1, media_id: MEDIA.overlayBg, media_url: "/api/media/7", source_region_id: null, position: 0, caption: "Carnival grounds map" },
    { id: 2, media_id: MEDIA.overlayFg, media_url: "/api/media/8", source_region_id: null, position: 1, caption: "Ticket stub grid" },
  ] };
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}?puzzle=3`, { h: 900, state: { images: imgs } });
  await page.getByText("Cotton Candy Colours").first().waitFor();
  await page.waitForTimeout(800);
  await page.getByLabel("Overlay").first().click();
  await page.waitForTimeout(800);
  await page.getByRole("checkbox", { name: "Layer" }).nth(1).check();
  await page.getByRole("button", { name: "Start" }).click();
  await page.waitForTimeout(1500);
  const slider = page.locator('xpath=//*[normalize-space(text())="Opacity"]/following::*[@role="slider"][1]');
  await slider.focus();
  for (let i = 0; i < 45; i++) await page.keyboard.press("ArrowLeft");
  await page.waitForTimeout(500);
  await save(page, "17-overlay.png");
  await ctx.close();
};

shots["16"] = async () => {
  const { page, ctx } = await openPage(`/hunts/${HUNT_UID}`, { h: 900 });
  await waitBoard(page);
  await page.getByRole("button", { name: "New group" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Group name").fill("The Haunted House");
  await dlg.getByLabel("Type").click();
  await page.waitForTimeout(500);
  const box = await dlg.boundingBox();
  await save(page, "16-new-group-modal.png", { clip: { x: box.x - 30, y: box.y - 30, width: box.width + 60, height: box.height + 200 } });
  await ctx.close();
};

for (const id of Object.keys(shots)) {
  if (!wanted(id)) continue;
  try { await shots[id](); } catch (e) { console.log(`FAILED ${id}: ${e.message.split("\n")[0]}`); results.push(`${id}: FAILED`); }
}
console.log("\nunmocked API calls:", [...unmocked]);
console.log("console errors:", consoleErrors.slice(0, 20));
await browser.close();
