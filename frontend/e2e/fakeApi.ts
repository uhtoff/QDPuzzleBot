// A small stateful fake of the dashboard's API, for the browser tests. It starts from the user
// guide's invented hunt (ops/guide-screenshots/fixtures.mjs), gives puzzle 31 given answers,
// expected counts and a matching tab, and answers the given-answer routes with the server's
// semantics (bot/web/actions.py) against in-memory state, so the hunt GET that follows a
// mutation returns the new state. It is test infrastructure, not a second server.
import fs from "node:fs";
import path from "node:path";
import type { Page, Route, WebSocketRoute } from "@playwright/test";
import { applyPriorities, buildFixtures, FIXED_NOW, HUNT_UID, ORIGIN } from "../../ops/guide-screenshots/fixtures.mjs";
import { givenKey } from "../src/lib/given";
import type { BoardGroup, EvidenceItem, GivenAnswer, HuntDetail, MediaMark, MiniPuzzle, PriorityInfo, Puzzle, PuzzleImage } from "../src/types";
import { DIST } from "./global-setup";

export { HUNT_UID, ORIGIN };
export const FORTUNE = 31;
export const TOWER = 311, MOON = 312, STAR = 313, WHEEL = 314, HERMIT = 315;
/** A puzzle with given answers and no minis (the hint, no button). */
export const SWORD = 32;

/** Puzzle 31's given answers: [answer, minis it is on, feeds nothing]. Ids 2000 + index. */
const GIVEN: [string, number[], boolean?][] = [
  ["SEVEN SWORDS", []], ["CHARIOT", [TOWER]], ["LIGHTNING", [TOWER, STAR]], ["FALLING STONE", [TOWER]],
  ["CRESCENT", [MOON]], ["TIDE", [MOON, WHEEL]], ["LANTERN", []], ["NORTH", [STAR]], ["FORTUNE", [WHEEL]],
  ["HOURGLASS", [], true], ["STAFF OF THE HERMIT", []], ["SPOKE", []], ["CANDLE", [HERMIT]], ["WISHING WELL", []],
];
export const ID: Record<string, number> = Object.fromEntries(GIVEN.map(([a], i) => [a, 2000 + i]));
/** The Tower: 3 confirmed and exactly full; The Moon: 4 as a guess; The Star: 4 confirmed with room; the rest none. */
const EXPECTED: Record<number, [number | null, boolean]> = {
  [TOWER]: [3, true], [MOON]: [4, false], [STAR]: [4, true], [WHEEL]: [null, true], [HERMIT]: [null, true],
};
export const MATCHING_URL = "https://docs.google.com/spreadsheets/d/carnival-31/edit#gid=77";

/** Puzzles the evidence items use: The Big Top is solved, The Midway is not. */
export const BIG_TOP = 102, MIDWAY = 101, COTTON_CANDY = 3, GUESS_WEIGHT = 4, DUCK_POND = 5;
/** A 1x1 image, so a thumbnail loads without a request. */
const PIXEL = "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/>";
const evidenceItem = (id: number, note: string, source: [number, string], target: [number, string],
  over: Partial<EvidenceItem> = {}): EvidenceItem => ({
  id, note, source_puzzle_id: source[0], source_puzzle_name: source[1], source_sheet_id: null,
  source_sheet_name: null, source_region_id: null, source_region_name: null,
  target_puzzle_id: target[0], target_puzzle_name: target[1], media_id: null, media_url: null,
  created_at: `2026-12-19T1${id % 10}:00:00Z`, used: null, ...over,
});
/** The hunt's evidence: ids 4001 + index. None has a target that is a given-answers puzzle. */
export const EVIDENCE: EvidenceItem[] = [
  // Its target is solved, so it is used without a mark.
  evidenceItem(4001, "RED CLUE", [COTTON_CANDY, "Cotton Candy Colours"], [BIG_TOP, "The Big Top"]),
  // Its target is open: shown.
  evidenceItem(4002, "BLUE CLUE", [DUCK_POND, "Duck Pond"], [MIDWAY, "The Midway"]),
  // Target solved too: used, until someone marks it not used.
  evidenceItem(4003, "GREEN CLUE", [GUESS_WEIGHT, "Guess Your Weight"], [BIG_TOP, "The Big Top"]),
  // A piece with an image, attached from Cotton Candy Colours to The Midway.
  evidenceItem(4004, "PIECE", [COTTON_CANDY, "Cotton Candy Colours"], [MIDWAY, "The Midway"],
    { media_id: 7001, media_url: PIXEL }),
];

/** The routes a test can fail or hold. */
export type RouteKey = "placement" | "answer_placement" | "feeds_nothing" | "given_expected" | "edit" | "remove" | "rebuild" | "evidence"
  | "mark_create" | "mark_edit" | "mark_delete" | "media_upload" | "sheet_move" | "sheet_own" | "collect" | "change_type"
  | "convert_preview" | "convert" | "change_preview" | "puzzle_edit" | "group_priority" | "group_link";
export interface Sent { method: string; path: string; body: unknown }
interface Failure { status: number; body: unknown }
interface Hold { key: RouteKey; arrived: Promise<void>; release: () => void; markArrived: () => void; gate: Promise<void> }
type Reply = { status: number; body: unknown; headers?: Record<string, string>; png?: Buffer };

const clone = <T>(o: T): T => JSON.parse(JSON.stringify(o)) as T;
const json = (body: unknown, status = 200): Reply => ({ status, body });
const normalise = (s: string) => s.trim().replace(/\s+/g, " ").toUpperCase();
/** The routes whose service seam is `@pushes_board()` on the server: a success publishes one
 *  board event, even when nothing changed. */
const PUSHES_BOARD: ReadonlySet<RouteKey> = new Set(["placement", "answer_placement", "feeds_nothing", "given_expected", "edit", "remove",
  // PATCH /api/evidence/<id> notifies the board unconditionally (update_evidence's _notify_board).
  "evidence",
  // The sheet moves: after_block_move pushes the board once the tabs have new addresses, and a
  // collect pushes it as each sheet lands and again at the end.
  "sheet_move", "sheet_own", "collect",
  // convert_tag_group_type, convert_to_puzzle.
  "change_type", "convert",
  // PATCH /puzzles/<id> and set_group_priority.
  "puzzle_edit", "group_priority",
  // POST /groups/<id>/link.
  "group_link"]);

export class FakeApi {
  readonly detail: HuntDetail;
  /** The hunt's evidence, as GET /api/evidence returns it; PATCH changes it. */
  readonly evidence: EvidenceItem[] = clone(EVIDENCE);
  /** Every /api request, in order. */
  readonly requests: Sent[] = [];
  /** /api requests nothing here answers: a test fails if any is left at its end. */
  readonly unmocked: string[] = [];
  /** What the server would say of a group about to become a plain Group (the preview's fields);
   *  `fails`: that request fails. */
  readonly changeType = { can_delete: true, target_chat_used: false, fails: false };
  /** What the convert-to-feeder preview says of the group's general chat. */
  readonly convert = { chat_used: false };
  rebuildReply: unknown = { ok: true, problems: [] };
  /** Board events sent: the page's own writes echoed, and `fromOutside` pushes. */
  boardPushes = 0;
  private failures = new Map<RouteKey, Failure[]>();
  private holds: Hold[] = [];
  private mediaHolds = new Map<number, { markArrived: () => void; gate: Promise<void> }>();
  private ws: WebSocketRoute | null = null;
  /** Each presence claim the page sent on the activity socket, in order (`channels` of the frame). */
  readonly presenceFrames: string[][] = [];
  /** How many times the page has opened the activity socket. */
  socketsOpened = 0;
  /** Each puzzle's image strip (GET /api/puzzles/<id>/images); none by default. */
  readonly puzzleImages = new Map<number, PuzzleImage[]>();
  /** Pictures served at /api/media/<id>, as PNG bytes. */
  readonly media = new Map<number, Buffer>();
  /** Each picture's marks, in stored order, with the server's per-picture change number. */
  readonly marks = new Map<number, MediaMark[]>();
  private markSeq = new Map<number, number>();
  private nextMarkId = 60001;
  private nextMediaId = 9900;
  /** The upload limit /api/auth/me reports (as the server does); null leaves it out. */
  uploadMaxBytes: number | null = null;
  private nextImageId = 950;
  /** Each picture's caption, as PATCH /api/media/<id> set it. */
  readonly captions = new Map<number, string>();

  constructor() {
    const fx = buildFixtures();
    this.detail = clone(fx.detail) as unknown as HuntDetail;
    this.eachCopy(FORTUNE, (p) => {
      p.given_answers = GIVEN.map(([answer, placed_on, fn], i) => ({
        id: 2000 + i, answer, position: i + 1, feeds_nothing: !!fn, placed_on: [...placed_on],
      }));
      p.sheets = [...(p.sheets ?? []), { id: 520, name: "Matching", page_id: "77", url: MATCHING_URL, matching: true }];
      for (const m of p.mini_puzzles) [m.given_expected, m.given_expected_confirmed] = EXPECTED[m.id];
    });
    this.eachCopy(SWORD, (p) => {
      p.given_answers = [{ id: 3000, answer: "SCIMITAR", position: 1, feeds_nothing: false, placed_on: [] }];
    });
    for (const g of this.detail.board) for (const top of g.puzzles) for (const p of [top, ...top.mini_puzzles]) {
      this.ownPriority.puzzles.set(p.id, p.priority_info?.own ?? null);
    }
    // A files hunt: every puzzle starts in a file of its own (sheet engine stage 4).
    for (const g of this.detail.board) for (const p of g.puzzles) p.sheet_file = { kind: "own", file_id: `file-${p.id}`, groups: [] };
  }

  // ---- a group's file (bot/core/sheet_ops.py) ---------------------------------------------------

  private group(id: number) {
    return this.detail.board.find((g) => g.tag_group_id === id);
  }
  /** ensure_group_file: the group's file is the one its target's tab is in; a file of the
   *  target's own becomes the group's. Returns the file id, or null when it can have none. */
  private ensureGroupFile(groupId: number): { fileId: string; made: boolean } | null {
    const g = this.group(groupId);
    const target = g?.puzzles.find((p) => p.id === g.target_puzzle_id);
    if (!g || !target?.sheet_file || target.sheet_file.kind === "hunt") return null;
    const fileId = target.sheet_file.file_id;
    if (g.file_url) return { fileId, made: false };
    const sharing = this.detail.board.filter((o) => o.file_url && o.puzzles.some(
      (p) => p.id === o.target_puzzle_id && p.sheet_file?.file_id === fileId));
    const names = [...sharing.map((o) => o.name), g.name];
    for (const o of [...sharing, g]) {
      o.file_url = `https://docs.google.com/spreadsheets/d/${fileId}`;
      o.file_groups = names;
    }
    const groups = [...sharing, g].map((o) => ({ id: o.tag_group_id, name: o.name }));
    for (const o of this.detail.board) for (const p of o.puzzles) {
      if (p.sheet_file?.file_id === fileId) p.sheet_file = { kind: "group", file_id: fileId, groups };
    }
    return { fileId, made: true };
  }
  private moveSheetInto(puzzleId: number, groupId: number, fileId: string) {
    const g = this.group(groupId)!;
    const groups = this.detail.board.filter((o) => o.file_url === g.file_url)
      .map((o) => ({ id: o.tag_group_id, name: o.name }));
    this.eachCopy(puzzleId, (p) => { p.sheet_file = { kind: "group", file_id: fileId, groups }; });
  }

  // ---- state -----------------------------------------------------------------------------------

  /** Apply *fn* to every copy of the puzzle on the board (a puzzle can sit in several groups). */
  eachCopy(id: number, fn: (p: Puzzle) => void) {
    for (const g of this.detail.board) for (const p of g.puzzles) if (p.id === id) fn(p);
  }
  puzzle(id = FORTUNE): Puzzle {
    for (const g of this.detail.board) for (const p of g.puzzles) if (p.id === id) return p;
    throw new Error(`no puzzle ${id}`);
  }
  given(id: number): GivenAnswer | undefined {
    return (this.puzzle().given_answers ?? []).find((a) => a.id === id);
  }
  set canManage(on: boolean) { this.detail.hunt.can_manage = on; }

  /** Change the state the way another solver would, then tell the page as the server does. */
  async fromOutside(change: (api: this) => void) {
    change(this);
    await this.pushBoard();
  }
  removeGiven(answerId: number) {
    this.eachCopy(FORTUNE, (p) => { p.given_answers = (p.given_answers ?? []).filter((a) => a.id !== answerId); });
  }
  placeGiven(answerId: number, miniIds: number[]) {
    this.eachCopy(FORTUNE, (p) => {
      const a = p.given_answers!.find((x) => x.id === answerId)!;
      a.placed_on = [...miniIds];
      a.feeds_nothing = false;
    });
  }
  removeMini(miniId: number) {
    this.eachCopy(FORTUNE, (p) => {
      p.mini_puzzles = p.mini_puzzles.filter((m) => m.id !== miniId);
      for (const a of p.given_answers ?? []) a.placed_on = (a.placed_on ?? []).filter((id) => id !== miniId);
    });
  }

  /** The board event the server publishes after a change (`{"type": "board", "uid"}`). */
  async pushBoard() {
    if (!this.ws) throw new Error("the page has not opened the activity socket");
    this.boardPushes++;
    this.ws.send(JSON.stringify({ type: "board", uid: HUNT_UID }));
  }

  /** Drop the activity socket from the server side, as a network blip would. */
  async dropActivitySocket() {
    if (!this.ws) throw new Error("the page has not opened the activity socket");
    const ws = this.ws;
    this.ws = null;
    await ws.close({ code: 1006 });
  }

  /** A picture's marks (a copy). */
  marksOn(mediaId: number): MediaMark[] {
    return clone(this.marks.get(mediaId) ?? []);
  }
  /** Change a mark the way another solver would (e.g. lock a piece), and push it as the server does. */
  async changeMarkFromOutside(mediaId: number, markId: number, change: (m: MediaMark) => void) {
    const m = (this.marks.get(mediaId) ?? []).find((x) => x.id === markId);
    if (!m) throw new Error(`no mark ${markId}`);
    change(m);
    this.pushMarkup(mediaId, { op: "upsert", mark: clone(m) });
  }
  /** Remove a mark the way another solver would, and push it as the server does. */
  async removeMarkFromOutside(mediaId: number, markId: number) {
    const list = this.marks.get(mediaId) ?? [];
    const at = list.findIndex((x) => x.id === markId);
    if (at < 0) throw new Error(`no mark ${markId}`);
    list.splice(at, 1);
    this.pushMarkup(mediaId, { op: "delete", mark_id: markId });
  }
  /** The "markup" event the server publishes after each write (actions._notify_markup):
   *  numbered per picture, the change itself in the event. */
  private pushMarkup(mediaId: number, change: Record<string, unknown>) {
    const seq = (this.markSeq.get(mediaId) ?? 0) + 1;
    this.markSeq.set(mediaId, seq);
    if (change.mark) (change.mark as MediaMark).seq = seq;
    this.ws?.send(JSON.stringify({ type: "markup", uid: HUNT_UID, media_id: mediaId, seq, ...change }));
  }

  // ---- failures and holds ----------------------------------------------------------------------

  /** The next request to *key* fails with *status* (and *body*, e.g. `{error: "not_placed"}`). */
  failNext(key: RouteKey, status = 500, body: unknown = {}) {
    const list = this.failures.get(key) ?? [];
    list.push({ status, body });
    this.failures.set(key, list);
  }
  /** The next request to *key* waits until `release()`; `arrived` resolves when it is made.
   *  The state changes (and the reply is worked out) only on release, as on a slow server. */
  hold(key: RouteKey): { arrived: Promise<void>; release: () => void } {
    let markArrived!: () => void;
    let release!: () => void;
    const arrived = new Promise<void>((r) => { markArrived = r; });
    const gate = new Promise<void>((r) => { release = r; });
    const h: Hold = { key, arrived, release, markArrived, gate };
    this.holds.push(h);
    return { arrived, release };
  }

  /** The next GET of picture *id* waits until `release()`; `arrived` resolves when it is made. */
  holdMedia(id: number): { arrived: Promise<void>; release: () => void } {
    let markArrived!: () => void;
    let release!: () => void;
    const arrived = new Promise<void>((r) => { markArrived = r; });
    const gate = new Promise<void>((r) => { release = r; });
    this.mediaHolds.set(id, { markArrived, gate });
    return { arrived, release };
  }

  /** The requests that change something (everything but GET). */
  mutations(): Sent[] {
    return this.requests.filter((r) => r.method !== "GET");
  }

  // ---- the page --------------------------------------------------------------------------------

  async attach(page: Page) {
    await page.context().route("**/*", (r) => this.serve(r));
    await page.routeWebSocket(/\/api\/ws\/activity/, (ws) => {
      this.ws = ws;
      this.socketsOpened++;
      ws.onMessage((m) => {
        try {
          const f = JSON.parse(String(m));
          if (f?.type === "presence") this.presenceFrames.push(f.channels);
        } catch { /* not ours */ }
      });
    });
    await page.clock.setFixedTime(FIXED_NOW);
  }

  private async serve(r: Route) {
    const req = r.request();
    const url = new URL(req.url());
    if (url.origin !== ORIGIN) return r.abort();
    if (!url.pathname.startsWith("/api/")) {
      let file = path.join(DIST, url.pathname);
      if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) file = path.join(DIST, "index.html");
      return r.fulfill({ path: file });
    }
    let body: unknown = null;
    try { body = req.postData() ? JSON.parse(req.postData()!) : null; } catch { body = req.postData(); }
    this.requests.push({ method: req.method(), path: url.pathname, body });
    const held = req.method() === "GET" ? this.mediaHolds.get(Number(/^\/api\/media\/(\d+)$/.exec(url.pathname)?.[1])) : undefined;
    if (held) {
      this.mediaHolds.delete(Number(/^\/api\/media\/(\d+)$/.exec(url.pathname)![1]));
      held.markArrived();
      await held.gate;
    }
    const upload = req.method() === "POST" && url.pathname === `/api/hunts/${HUNT_UID}/media`;
    if (upload) await this.waitHold("media_upload");
    const reply = upload ? this.upload(req.postDataBuffer()) : await this.answer(req.method(), url.pathname, body as Record<string, unknown> | null);
    // As the server does: the service call publishes the board event (WebNotifier, via
    // `@pushes_board()`) before the route returns, so it reaches the page around the reply.
    const key = routeKey(req.method(), url.pathname);
    if (key && PUSHES_BOARD.has(key) && reply.status < 300 && this.ws) await this.pushBoard();
    if (reply.png) return r.fulfill({ status: reply.status, contentType: "image/png", body: reply.png });
    return r.fulfill({ status: reply.status, contentType: "application/json", headers: reply.headers,
      body: JSON.stringify(reply.body) });
  }

  /** POST /api/hunts/<uid>/media: keep the PNG out of the multipart body and serve it from then on. */
  private upload(raw: Buffer | null): Reply {
    const start = raw ? raw.indexOf(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) : -1;
    const iend = raw ? raw.indexOf("IEND") : -1;
    if (!raw || start < 0 || iend < 0) return json({ error: "bad_upload" }, 400);
    const bytes = Buffer.from(raw.subarray(start, iend + 8));
    const id = this.nextMediaId++;
    this.media.set(id, bytes);
    return json({ id, url: `/api/media/${id}`, width: bytes.readUInt32BE(16), height: bytes.readUInt32BE(20), tile_status: "none" }, 201);
  }

  private async waitHold(key: RouteKey) {
    const i = this.holds.findIndex((h) => h.key === key);
    if (i > -1) {
      const [h] = this.holds.splice(i, 1);
      h.markArrived();
      await h.gate;
    }
  }

  private async answer(method: string, p: string, body: Record<string, unknown> | null): Promise<Reply> {
    const key = routeKey(method, p);
    if (key) {
      await this.waitHold(key);
      const f = this.failures.get(key)?.shift();
      if (f) return json(f.body, f.status);
    }
    const r = this.route(method, p, body ?? {});
    if (r) return r;
    this.unmocked.push(`${method} ${p}`);
    return json({ error: "not_mocked" }, 404);
  }

  /** Hand-added tabs nobody has registered (GET/POST /hunts/<uid>/unregistered-tabs). */
  unregisteredTabs: { spreadsheet_id: string; page_id: string; title: string; place: string; url: string; puzzle_id: number | null }[] = [];

  /** The site's puzzle templates (GET /sheet-templates); none unless a test sets them. */
  templates: { id: string; name: string }[] = [];

  /** Set: the answer to every unlink or delete of a sheet. */
  sheetRefusal: Reply | null = null;

  /** register_tab (bot/web/actions.py): the tab leaves the list and joins the puzzle's sheets,
   *  or the hunt's. */
  private registerTab(b: Record<string, unknown>): Reply {
    const at = this.unregisteredTabs.findIndex((t) => t.spreadsheet_id === b.spreadsheet_id && t.page_id === b.page_id);
    if (!("puzzle_id" in b)) return json({ error: "bad_request" }, 400);
    if (at < 0) return json({ error: "tab_not_found" }, 409);
    const [t] = this.unregisteredTabs.splice(at, 1);
    const sheet = { id: 900 + Number(t.page_id), name: t.title, page_id: t.page_id, url: t.url };
    if (b.puzzle_id === null) this.detail.hunt_sheets.push(sheet);
    else this.eachCopy(b.puzzle_id as number, (p) => { p.sheets = [...p.sheets, sheet]; });
    return json({ ok: true, moved: false, original_left: false, sheet });
  }

  /** What was set by hand; what shows is worked out from it after each change. */
  private readonly ownPriority = { puzzles: new Map<number, string | null>(), groups: new Map<number, string | null>() };
  /** _set_priority / set_group_priority: a value below what holds it up is refused. */
  private setPriority(own: Map<number, string | null>, id: number, at: { priority?: string | null; priority_info?: PriorityInfo | null }, value: string): Reply {
    if (at.priority === "solved") return json({ error: "puzzle_solved", message: "It is solved." }, 409);
    const order = ["low", "medium", "high", "very high"];
    const floor = at.priority_info?.floor;
    if (value !== "follow" && floor && order.indexOf(value) < order.indexOf(floor)) {
      return json({ error: "priority_too_low", message: "That is lower than what it feeds." }, 409);
    }
    own.set(id, value === "follow" ? null : value);
    this.refreshPriorities();
    return json({ ok: true });
  }
  /** After a test changes the board by hand: what everything shows now. */
  refreshPriorities() {
    applyPriorities(this.detail.board, this.ownPriority.puzzles, this.ownPriority.groups);
  }

  /** A picture the fake hunt holds: given bytes, or named by an evidence item or puzzle image. */
  private knownMedia(id: number): boolean {
    return this.media.has(id)
      || this.evidence.some((e) => e.media_id === id)
      || [...this.puzzleImages.values()].some((list) => list.some((im) => im.media_id === id));
  }

  /** retag_puzzle, for a plain group (no target) only: membership, and with it the Unassigned
   *  bucket (bot/web/data.py). Anything else about a retag is not faked. */
  private retagPlain(pid: number, b: Record<string, unknown>): Reply | null {
    const g = this.detail.board.find((x) => x.group_code === b.group_code);
    if (!g || g.target_puzzle_id !== 0) return null;
    const pz = this.puzzle(pid);
    const plain = this.detail.board.filter((x) => x.bucket == null && x.target_puzzle_id === 0);
    const joined = new Set(plain.filter((x) => x.puzzles.some((y) => y.id === pid)).map((x) => x.tag_group_id));
    if (b.mode === "remove") joined.delete(g.tag_group_id);
    else {
      if (b.mode === "move") joined.clear();
      joined.add(g.tag_group_id);
    }
    const rounds = [
      ...pz.rounds.filter((r) => !plain.some((x) => x.tag_group_id === r.id)),
      ...plain.filter((x) => joined.has(x.tag_group_id)).map((x) => ({
        id: x.tag_group_id, name: x.name, group_code: x.group_code, is_target_of: false, edges: ["none"], group_type: "Group",
      })),
    ];
    const next = { ...clone(pz), rounds };
    for (const x of plain) {
      x.puzzles = x.puzzles.filter((y) => y.id !== pid);
      if (joined.has(x.tag_group_id)) x.puzzles.push(clone(next));
    }
    const bucket = this.detail.board.find((x) => x.bucket === "unassigned")!;
    bucket.puzzles = bucket.puzzles.filter((y) => y.id !== pid);
    if (joined.size === 0) bucket.puzzles.push(clone(next));
    return json({ ok: true });
  }

  private route(method: string, p: string, b: Record<string, unknown>): Reply | null {
    const fx = buildFixtures();
    let m: RegExpMatchArray | null;
    if (method === "GET") {
      if (p === "/api/auth/site") return json({ name: "Puzzbot", test_instance: false, contact: "" });
      if (p === "/api/auth/me") return json({ authenticated: true, user: fx.me, ...(this.uploadMaxBytes != null ? { upload_max_bytes: this.uploadMaxBytes } : {}) });
      if (p === "/api/hunts") return json(fx.hunts);
      if (p === `/api/hunts/${HUNT_UID}`) return json(this.detail);
      if (p === `/api/hunts/${HUNT_UID}/unregistered-tabs`) return json({ tabs: clone(this.unregisteredTabs), unread: [] });
      if (p === "/api/sheet-templates") return json({ templates: clone(this.templates) });
      if (p === "/api/guilds") return json({ guilds: fx.guilds });
      if (p === "/api/evidence") return json(clone(this.evidence));
      if (/^\/api\/hunts\/[^/]+\/canvases$/.test(p)) return json({ canvases: [] });
      if ((m = p.match(/^\/api\/puzzles\/(\d+)\/images$/))) return json(clone(this.puzzleImages.get(+m[1]) ?? []));
      // As the server: any picture the hunt holds has a mark-up list (often empty), including
      // evidence and puzzle images a test never gave bytes to — strip thumbnails ask for it.
      if ((m = p.match(/^\/api\/media\/(\d+)\/markup$/)) && this.knownMedia(+m[1])) {
        return { status: 200, body: this.marksOn(+m[1]), headers: { "X-Markup-Seq": String(this.markSeq.get(+m[1]) ?? 0) } };
      }
      if ((m = p.match(/^\/api\/media\/(\d+)\/info$/)) && this.media.has(+m[1])) return json({ id: +m[1], caption: this.captions.get(+m[1]) ?? null });
      if ((m = p.match(/^\/api\/media\/(\d+)$/)) && this.media.has(+m[1])) return { status: 200, body: null, png: this.media.get(+m[1]) };
      if (/^\/api\/channels\/\d+\/messages$/.test(p)) return json({ messages: [] });
      if (/^\/api\/rollups\/\d+\/answers$/.test(p)) return json({ mode: "round", answers: [] });
      if ((m = p.match(/^\/api\/tag_groups\/(\d+)\/change-type\/preview$/)) && this.group(+m[1])) {
        if (this.changeType.fails) return json({ error: "internal" }, 500);
        const g = this.group(+m[1])!;
        const target = g.puzzles.find((x) => x.id === g.target_puzzle_id);
        const can_delete = target != null && this.changeType.can_delete;
        const kept = this.keptTarget(g);
        return json({ target: target ? { id: target.id, name: target.name } : null, can_delete,
          kept: kept ? { id: kept.id, name: kept.name } : null,
          target_chat_used: can_delete && this.changeType.target_chat_used });
      }
      if (/^\/api\/puzzles\/\d+\/convert-to-feeder\/preview$/.test(p)) {
        return json({ orphan_count: 0, orphan_feeders: [], chat_used: this.convert.chat_used });
      }
      if (/^\/api\/avatars\/\w+\.svg$/.test(p)) return { status: 404, body: {} };
      return null;
    }
    if (method === "POST" && (m = p.match(/^\/api\/puzzles\/(\d+)\/convert-to-feeder$/))) {
      this.detail.board = this.detail.board.filter((g) => g.target_puzzle_id !== +m![1]);
      return json({ ok: true, orphaned: 0 });
    }
    if (method === "POST" && p === `/api/hunts/${HUNT_UID}/unregistered-tabs`) return this.registerTab(b);
    // Deleting a sheet and unlinking one: off the list either way (the tab itself is not faked).
    if (method === "POST" && (m = p.match(/^\/api\/puzzles\/(\d+)\/sheets$/)) && "template" in b) {
      const t = this.templates.find((x) => x.id === b.template);
      if (!t) return json({ error: "template_not_found" }, 409);
      const sheet = { id: 950 + Number(t.id), name: t.name, page_id: t.id, url: `https://docs.google.com/spreadsheets/d/x/edit#gid=${t.id}` };
      this.eachCopy(+m[1], (pz) => { pz.sheets = [...pz.sheets, sheet]; });
      return json({ ok: true, sheet });
    }
    if ((m = p.match(/^\/api\/(puzzles|hunts)\/([\w-]+)\/sheets\/(\d+)(\/unlink)?$/)) && method === (m[4] ? "POST" : "DELETE")) {
      if (this.sheetRefusal) return this.sheetRefusal;
      const keep = (x: { id: number }) => x.id !== +m![3];
      if (m[1] === "hunts") this.detail.hunt_sheets = this.detail.hunt_sheets.filter(keep);
      else this.eachCopy(+m[2], (pz) => { pz.sheets = pz.sheets.filter(keep); });
      return json({ ok: true });
    }
    if (method === "POST" && (m = p.match(/^\/api\/puzzles\/(\d+)\/images$/)) && typeof b.media_id === "number" && this.media.has(b.media_id)) {
      const list = this.puzzleImages.get(+m[1]) ?? [];
      this.puzzleImages.set(+m[1], list);
      const image: PuzzleImage = {
        id: this.nextImageId++, media_id: b.media_id, media_url: `/api/media/${b.media_id}`,
        source_region_id: null, position: list.length, caption: null,
      };
      list.push(image);
      return json(clone(image), 201);
    }
    if (method === "PATCH" && (m = p.match(/^\/api\/media\/(\d+)$/)) && this.media.has(+m[1]) && typeof b.caption === "string") {
      const caption = b.caption.trim();
      if (caption) this.captions.set(+m[1], caption); else this.captions.delete(+m[1]);
      for (const list of this.puzzleImages.values()) for (const im of list) if (im.media_id === +m[1]) im.caption = caption || null;
      return json({ id: +m[1], caption: caption || null });
    }
    if ((m = p.match(/^\/api\/media\/(\d+)\/markup(?:\/(\d+))?$/)) && this.media.has(+m[1])) {
      return this.markup(method, +m[1], m[2] == null ? null : +m[2], b);
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/given\/(\d+)\/placement$/)) && method === "POST") {
      return this.place(+m[1], +m[2], b);
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/given\/(\d+)\/feeds_nothing$/)) && method === "POST") {
      const id = +m[2];
      if (typeof b.on !== "boolean") return json({ error: "bad_request" }, 400);
      if (!this.puzzleGiven(+m[1], id)) return json({ error: "given_not_found" }, 404);
      this.eachCopy(+m[1], (pz) => {
        const a = pz.given_answers!.find((x) => x.id === id)!;
        a.feeds_nothing = b.on as boolean;
        if (b.on) a.placed_on = [];
      });
      return json(this.givenState(+m[1]));
    }
    // A group's own page: two groups never share one (bot/core/group_link.py).
    if ((m = p.match(/^\/api\/groups\/(\d+)\/link$/)) && method === "POST") {
      const g = this.group(+m[1]);
      if (!g) return json({ error: "round_not_found" }, 404);
      const now = g.page_url ?? "";
      if (b.expected_url !== now) return json({ error: "url_changed", current_url: now }, 409);
      if (b.unlink === true) { g.page_url = null; return json({ ok: true }); }
      if (typeof b.url !== "string" || !/^https?:\/\//.test(b.url)) return json({ error: "bad_url" }, 400);
      const clear = (b.clear_group_ids as number[] | undefined) ?? [];
      const left = this.detail.board.filter((o) => o !== g && o.page_url === b.url && !clear.includes(o.tag_group_id));
      if (left.length) return json({ error: "page_taken", group_ids: left.map((o) => o.tag_group_id) }, 409);
      for (const o of this.detail.board) if (clear.includes(o.tag_group_id)) o.page_url = null;
      g.page_url = b.url;
      return json({ ok: true });
    }
    // Only the priority of a puzzle edit is faked.
    if ((m = p.match(/^\/api\/puzzles\/(\d+)$/)) && method === "PATCH" && typeof b.priority === "string") {
      return this.setPriority(this.ownPriority.puzzles, +m[1], this.puzzle(+m[1]), b.priority);
    }
    if ((m = p.match(/^\/api\/tag_groups\/(\d+)\/priority$/)) && method === "POST" && typeof b.priority === "string") {
      const g = this.group(+m[1]);
      if (!g) return json({ error: "group_not_found" }, 404);
      return g.target_puzzle_id
        ? this.setPriority(this.ownPriority.puzzles, g.target_puzzle_id, g, b.priority)
        : this.setPriority(this.ownPriority.groups, g.tag_group_id, g, b.priority);
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/given_expected$/)) && method === "POST") {
      const count = b.count;
      if (!("count" in b) || (count !== null && (typeof count !== "number" || !Number.isInteger(count) || count < 1 || count > 200))) {
        return json({ error: "bad_count", max: 200 }, 400);
      }
      const confirmed = b.guess !== true;
      const parent = this.detail.board.flatMap((g) => g.puzzles).find((pz) => pz.mini_puzzles.some((mm) => mm.id === +m![1]));
      if (!parent) {
        const any = this.detail.board.flatMap((g) => g.puzzles).some((pz) => pz.id === +m![1]);
        return any ? json({ error: "not_a_mini" }, 400) : json({ error: "puzzle_not_found" }, 404);
      }
      if ((parent.given_answers ?? []).length === 0) return json({ error: "no_given_answers" }, 400);
      let found = false;
      for (const g of this.detail.board) for (const pz of g.puzzles) for (const mm of pz.mini_puzzles) {
        if (mm.id !== +m[1]) continue;
        found = true;
        mm.given_expected = count as number | null;
        mm.given_expected_confirmed = count === null ? true : confirmed;
      }
      if (!found) return json({ error: "puzzle_not_found" }, 404);
      return json({ given_expected: count, given_expected_confirmed: count === null ? true : confirmed });
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/given\/(\d+)$/)) && (method === "PATCH" || method === "DELETE")) {
      const pid = +m[1], id = +m[2];
      if (!this.puzzleGiven(pid, id)) return json({ error: "given_not_found" }, 404);
      if (method === "DELETE") {
        this.eachCopy(pid, (pz) => { pz.given_answers = pz.given_answers!.filter((a) => a.id !== id); });
      } else {
        if (typeof b.answer !== "string" || !normalise(b.answer)) return json({ error: "bad_answer" }, 400);
        const text = normalise(b.answer);
        const others = this.puzzle(pid).given_answers!.filter((a) => a.id !== id).map((a) => givenKey(a.answer));
        if (b.confirm_duplicate !== true && others.includes(givenKey(text))) return json({ error: "given_duplicate" }, 409);
        this.eachCopy(pid, (pz) => { pz.given_answers!.find((a) => a.id === id)!.answer = text; });
      }
      return json({ given_answers: clone(this.puzzle(pid).given_answers) });
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/answers\/(\d+)\/placement$/)) && method === "POST") {
      if (b.mode !== "remove") return null; // place_puzzle_answer: only taking an answer off is faked
      const [pid, id] = [+m[1], +m[2]];
      const g = this.detail.board.find((x) => x.group_code === b.group_code);
      if (!g) return json({ error: "bad_group_code" }, 400);
      this.eachCopy(pid, (c) => {
        const a = c.answers.find((x) => x.id === id)!;
        a.placements = a.placements.filter((x) => x !== g.tag_group_id);
      });
      return json({ ok: true });
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/meta$/)) && method === "POST") return this.retagPlain(+m[1], b);
    if ((m = p.match(/^\/api\/evidence\/(\d+)$/)) && method === "PATCH") {
      // update_evidence, for the `used` mark only: true / false / null, anything else refused.
      const item = this.evidence.find((e) => e.id === +m![1]);
      if (!item) return json({ error: "not_found" }, 404);
      if (Object.keys(b).some((k) => k !== "used")) return null; // only `used` is faked
      if (!("used" in b) || (b.used !== true && b.used !== false && b.used !== null)) return json({ error: "bad_used" }, 400);
      item.used = b.used as boolean | null;
      return json({ id: item.id, target_puzzle_id: item.target_puzzle_id, note: item.note, media_id: item.media_id, used: item.used });
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/sheet\/move$/)) && method === "POST") {
      // move_sheet_into_group (bot/web/actions.py), with move_block's refusals that a page can meet.
      if (!this.detail.hunt.can_manage) return json({ error: "forbidden" }, 403);
      const pid = +m[1];
      if (typeof b.tag_group_id !== "number" || !this.group(b.tag_group_id)) return json({ error: "bad_group" }, 400);
      if (this.puzzle(pid).solved) return json({ error: "solved", message: "A solved puzzle's sheet stays where it is." }, 400);
      const file = this.ensureGroupFile(b.tag_group_id);
      if (!file) return json({ error: "target_not_in_a_file", message: "That group's target puzzle is a tab in the hunt's spreadsheet, not a file, so the group can't have a file." }, 400);
      if (this.puzzle(pid).sheet_file?.file_id === file.fileId) return json({ error: "already_there", message: "Its sheet is already there." }, 400);
      this.moveSheetInto(pid, b.tag_group_id, file.fileId);
      return json({ ok: true, url: `https://docs.google.com/spreadsheets/d/${file.fileId}/edit#gid=${pid}`,
        group: this.group(b.tag_group_id)!.name, file_made: file.made });
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/sheet\/own$/)) && method === "POST") {
      if (!this.detail.hunt.can_manage) return json({ error: "forbidden" }, 403);
      const pid = +m[1];
      if (this.puzzle(pid).sheet_file?.kind === "own") return json({ error: "already_there", message: "Its sheet is already there." }, 400);
      this.eachCopy(pid, (pz) => { pz.sheet_file = { kind: "own", file_id: `file-${pid}-again`, groups: [] }; });
      return json({ ok: true, url: `https://docs.google.com/spreadsheets/d/file-${pid}-again/edit#gid=1` });
    }
    if ((m = p.match(/^\/api\/tag_groups\/(\d+)\/collect-sheets$/)) && method === "POST") {
      // collect_group_sheets: replies 202 at once; the sheets then move in the background, the
      // board following each (here: all moved before the board event the reply is followed by).
      if (!this.detail.hunt.can_manage) return json({ error: "forbidden" }, 403);
      const g = this.group(+m[1]);
      if (!g) return json({ error: "round_not_found" }, 404);
      const file = this.ensureGroupFile(g.tag_group_id);
      const moving = file ? g.puzzles.filter((pz) => pz.id !== g.target_puzzle_id && pz.sheet_file
        && pz.sheet_file.file_id !== file.fileId) : [];
      for (const pz of moving) this.moveSheetInto(pz.id, g.tag_group_id, file!.fileId);
      return json({ ok: true, started: true, sheets: moving.length, group: g.name }, 202);
    }
    if ((m = p.match(/^\/api\/tag_groups\/(\d+)\/change-type$/)) && method === "POST") {
      // change_group_type. To a plain Group the target is kept in the group, or deleted; from
      // one, the kept puzzle becomes the target unless a new one is asked for (not faked
      // further than the type: no puzzle is made).
      if (!this.detail.hunt.can_manage) return json({ error: "forbidden" }, 403);
      const g = this.group(+m[1]);
      if (!g) return json({ error: "round_not_found" }, 404);
      if (b.type !== "Group") {
        if (g.target_puzzle_id) return null;
        const kept = b.new_target ? undefined : this.keptTarget(g);
        if (b.kept_puzzle_id != null && kept?.id !== b.kept_puzzle_id) return json({ error: "choice_changed" }, 409);
        g.group_type = b.type as string;
        if (kept) g.target_puzzle_id = kept.id;
        // A new puzzle is only named in the reply, as the group's name is what it gets.
        const target = kept ? { id: kept.id, name: kept.name, new: false } : { id: 9999, name: g.name, new: true };
        return json({ ok: true, summary: "", target });
      }
      const onTarget = b.on_target ?? "keep";
      if (onTarget !== "keep" && onTarget !== "delete") return json({ error: "invalid_on_target" }, 400);
      const target = g.target_puzzle_id;
      if (onTarget === "delete") {
        if (typeof b.expected_target_id !== "number") return json({ error: "invalid_expected_target_id" }, 400);
        if (b.expected_target_id !== target) return json({ error: "target_changed" }, 409);
        if (!this.changeType.can_delete) return json({ error: "no_category_keep_only" }, 400);
        for (const o of this.detail.board) o.puzzles = o.puzzles.filter((x) => x.id !== target);
      }
      g.group_type = "Group";
      g.target_puzzle_id = 0;
      return json({ ok: true, summary: "", ...(onTarget === "delete" ? { deleted: true } : {}) });
    }
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/given_matching\/rebuild$/)) && method === "POST") {
      if (!this.detail.hunt.can_manage) return json({ error: "forbidden" }, 403);
      if ((this.puzzle(+m[1]).given_answers ?? []).length === 0) return json({ error: "no_given_answers" }, 400);
      return json(this.rebuildReply);
    }
    return null;
  }

  /** PuzzleService.kept_target_for: a plain group's member with its name. */
  private keptTarget(g: BoardGroup) {
    if (g.target_puzzle_id) return undefined;
    const same = (n: string) => [g.name, `${g.name} - meta`].some((w) => n.localeCompare(w, undefined, { sensitivity: "base" }) === 0);
    return g.puzzles.find((x) => same(x.name));
  }

  /** create_mark / update_mark / delete_mark, for pieces (the kind these tests draw), with
   *  the lock rule: a locked piece refuses a PATCH that does not unlock it, and a DELETE. */
  private markup(method: string, mediaId: number, markId: number | null, b: Record<string, unknown>): Reply | null {
    const list = this.marks.get(mediaId) ?? [];
    this.marks.set(mediaId, list);
    const LOCKED = { error: "That piece is locked." };
    if (markId == null) {
      if (method !== "POST") return null;
      const mark = b.mark as Record<string, unknown> | undefined;
      if (!mark) return null;
      // Ink, text and stamps: stored as the server stores them (bot/core/markup.py), the shape
      // holding the points and, for text and stamps, the size (and a stamp's symbol).
      if (mark.kind !== "piece") {
        const ipts = mark.points as [number, number][];
        if (!Array.isArray(ipts) || ipts.length < 1) return json({ error: "bad mark" }, 400);
        const inked: MediaMark = {
          id: this.nextMarkId++, media_id: mediaId, kind: mark.kind as MediaMark["kind"],
          text: typeof mark.text === "string" ? mark.text : null,
          style: (b.style ?? {}) as MediaMark["style"],
          shape: { points: ipts, ...(mark.size !== undefined ? { size: mark.size as number } : {}),
                  ...(mark.symbol !== undefined ? { symbol: mark.symbol as string } : {}) },
        } as MediaMark;
        list.push(inked);
        const made: Record<string, unknown> = { op: "upsert", mark: clone(inked) };
        if (typeof b.client_token === "string") made.client_token = b.client_token;
        this.pushMarkup(mediaId, made);
        return json(clone(inked), 201);
      }
      const pts = mark.points as [number, number][];
      if (typeof mark.media !== "number" || typeof mark.w !== "number" || typeof mark.ar !== "number"
          || typeof mark.rot !== "number" || !Array.isArray(pts) || pts.length !== 1) {
        return json({ error: "bad piece" }, 400);
      }
      if (mark.z !== undefined && !validZ(mark.z)) return json({ error: "Piece order is out of range." }, 400);
      const saved: MediaMark = {
        id: this.nextMarkId++, media_id: mediaId, kind: "piece", text: null, style: {},
        shape: { points: pts, media: mark.media, w: mark.w, ar: mark.ar, rot: mark.rot, locked: mark.locked === true,
                ...(mark.z !== undefined ? { z: mark.z as number } : {}) },
      };
      list.push(saved);
      const change: Record<string, unknown> = { op: "upsert", mark: clone(saved) };
      if (typeof b.client_token === "string") change.client_token = b.client_token;
      this.pushMarkup(mediaId, change);
      return json(clone(saved), 201);
    }
    const at = list.findIndex((x) => x.id === markId);
    if (at < 0) return json({ error: "That mark doesn't exist." }, 404);
    const mark = list[at];
    if (method === "DELETE") {
      if (mark.kind === "piece" && mark.shape.locked) return json(LOCKED, 409);
      list.splice(at, 1);
      this.pushMarkup(mediaId, { op: "delete", mark_id: markId });
      return json({ ok: true });
    }
    if (method !== "PATCH") return null;
    if (mark.kind !== "piece") {
      // A move (points), a restyle or an edited text, as update_mark takes them.
      if (b.points) mark.shape.points = b.points as [number, number][];
      if (b.style) mark.style = { ...mark.style, ...(b.style as object) } as MediaMark["style"];
      if (typeof b.text === "string") mark.text = b.text;
      this.pushMarkup(mediaId, { op: "upsert", mark: clone(mark) });
      return json(clone(mark));
    }
    const piece = (b.piece ?? {}) as { w?: number; rot?: number; locked?: boolean; z?: number };
    if (mark.shape.locked && piece.locked !== false) return json(LOCKED, 409);
    if (piece.z !== undefined && !validZ(piece.z)) return json({ error: "Piece order is out of range." }, 400);
    if (b.points) mark.shape.points = b.points as [number, number][];
    for (const k of ["w", "rot", "locked", "z"] as const) if (piece[k] !== undefined) (mark.shape as Record<string, unknown>)[k] = piece[k];
    this.pushMarkup(mediaId, { op: "upsert", mark: clone(mark) });
    return json(clone(mark));
  }

  private puzzleGiven(pid: number, id: number) {
    return (this.puzzle(pid).given_answers ?? []).find((a) => a.id === id);
  }

  /** `place_given`: add / only / remove / clear, with its errors. */
  private place(pid: number, id: number, b: Record<string, unknown>): Reply {
    const mode = b.mode;
    if (mode !== "add" && mode !== "only" && mode !== "remove" && mode !== "clear") return json({ error: "bad_mode" }, 400);
    const miniId = b.mini_id;
    if (mode !== "clear" && typeof miniId !== "number") return json({ error: "bad_mini" }, 400);
    if (!this.puzzleGiven(pid, id)) return json({ error: "given_not_found" }, 404);
    const pz = this.puzzle(pid);
    if (mode !== "clear" && !pz.mini_puzzles.some((x) => x.id === miniId)) return json({ error: "bad_mini" }, 400);
    if (mode === "remove" && !(this.puzzleGiven(pid, id)!.placed_on ?? []).includes(miniId as number)) {
      return json({ error: "not_placed" }, 400);
    }
    this.eachCopy(pid, (c) => {
      const a = c.given_answers!.find((x) => x.id === id)!;
      const order = (ids: number[]) => c.mini_puzzles.map((x) => x.id).filter((x) => ids.includes(x));
      const on = a.placed_on ?? [];
      if (mode === "clear") a.placed_on = [];
      else if (mode === "remove") a.placed_on = on.filter((x) => x !== miniId);
      else {
        a.placed_on = mode === "only" ? [miniId as number] : order([...on, miniId as number]);
        a.feeds_nothing = false;
      }
    });
    return json(this.givenState(pid));
  }

  /** `_given_state`: the given answers and the minis' expected counts. */
  private givenState(pid: number) {
    const p = this.puzzle(pid);
    return {
      given_answers: clone(p.given_answers ?? []),
      minis: p.mini_puzzles.map((m: MiniPuzzle) => ({
        id: m.id, given_expected: m.given_expected ?? null, given_expected_confirmed: m.given_expected_confirmed ?? true,
      })),
    };
  }
}

function routeKey(method: string, p: string): RouteKey | null {
  if (/^\/api\/puzzles\/\d+\/convert-to-feeder\/preview$/.test(p)) return "convert_preview";
  if (/^\/api\/tag_groups\/\d+\/change-type\/preview$/.test(p)) return "change_preview";
  if (method === "GET") return null;
  if (method === "PATCH" && /^\/api\/puzzles\/\d+$/.test(p)) return "puzzle_edit";
  if (/^\/api\/tag_groups\/\d+\/priority$/.test(p)) return "group_priority";
  if (/^\/api\/groups\/\d+\/link$/.test(p)) return "group_link";
  if (/^\/api\/puzzles\/\d+\/convert-to-feeder$/.test(p)) return "convert";
  if (method === "POST" && /^\/api\/hunts\/[^/]+\/media$/.test(p)) return "media_upload";
  if (/\/given\/\d+\/placement$/.test(p)) return "placement";
  if (/\/answers\/\d+\/placement$/.test(p)) return "answer_placement";
  if (/\/given\/\d+\/feeds_nothing$/.test(p)) return "feeds_nothing";
  if (/\/given_expected$/.test(p)) return "given_expected";
  if (/\/given_matching\/rebuild$/.test(p)) return "rebuild";
  if (/\/given\/\d+$/.test(p)) return method === "DELETE" ? "remove" : "edit";
  if (/^\/api\/evidence\/\d+$/.test(p) && method === "PATCH") return "evidence";
  if (/^\/api\/puzzles\/\d+\/sheet\/move$/.test(p)) return "sheet_move";
  if (/^\/api\/puzzles\/\d+\/sheet\/own$/.test(p)) return "sheet_own";
  if (/^\/api\/tag_groups\/\d+\/collect-sheets$/.test(p)) return "collect";
  if (/^\/api\/tag_groups\/\d+\/change-type$/.test(p)) return "change_type";
  if (/^\/api\/media\/\d+\/markup$/.test(p) && method === "POST") return "mark_create";
  if (/^\/api\/media\/\d+\/markup\/\d+$/.test(p)) return method === "DELETE" ? "mark_delete" : "mark_edit";
  return null;
}

/** The server's rule for a piece's stacking value: a finite number, at most 1e9 either way. */
const validZ = (z: unknown): boolean => typeof z === "number" && Number.isFinite(z) && Math.abs(z) <= 1e9;
