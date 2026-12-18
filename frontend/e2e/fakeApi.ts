// A small stateful fake of the dashboard's API, for the browser tests. It starts from the user
// guide's invented hunt (ops/guide-screenshots/fixtures.mjs), gives puzzle 31 given answers,
// expected counts and a matching tab, and answers the given-answer routes with the server's
// semantics (bot/web/actions.py) against in-memory state, so the hunt GET that follows a
// mutation returns the new state. It is test infrastructure, not a second server.
import fs from "node:fs";
import path from "node:path";
import type { Page, Route, WebSocketRoute } from "@playwright/test";
import { buildFixtures, FIXED_NOW, HUNT_UID, ORIGIN } from "../../ops/guide-screenshots/fixtures.mjs";
import { givenKey } from "../src/lib/given";
import type { GivenAnswer, HuntDetail, MiniPuzzle, Puzzle } from "../src/types";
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

/** The routes a test can fail or hold. */
export type RouteKey = "placement" | "feeds_nothing" | "given_expected" | "edit" | "remove" | "rebuild";
export interface Sent { method: string; path: string; body: unknown }
interface Failure { status: number; body: unknown }
interface Hold { key: RouteKey; arrived: Promise<void>; release: () => void; markArrived: () => void; gate: Promise<void> }
type Reply = { status: number; body: unknown };

const clone = <T>(o: T): T => JSON.parse(JSON.stringify(o)) as T;
const json = (body: unknown, status = 200): Reply => ({ status, body });
const normalise = (s: string) => s.trim().replace(/\s+/g, " ").toUpperCase();
/** The routes whose service seam is `@pushes_board()` on the server: a success publishes one
 *  board event, even when nothing changed. */
const PUSHES_BOARD: ReadonlySet<RouteKey> = new Set(["placement", "feeds_nothing", "given_expected", "edit", "remove"]);

export class FakeApi {
  readonly detail: HuntDetail;
  /** Every /api request, in order. */
  readonly requests: Sent[] = [];
  /** /api requests nothing here answers: a test fails if any is left at its end. */
  readonly unmocked: string[] = [];
  rebuildReply: unknown = { ok: true, problems: [] };
  /** Board events sent: the page's own writes echoed, and `fromOutside` pushes. */
  boardPushes = 0;
  private failures = new Map<RouteKey, Failure[]>();
  private holds: Hold[] = [];
  private ws: WebSocketRoute | null = null;

  constructor() {
    const fx = buildFixtures();
    this.detail = clone(fx.detail) as unknown as HuntDetail;
    this.eachCopy(FORTUNE, (p) => {
      p.given_answers = GIVEN.map(([answer, placed_on, fn], i) => ({
        id: 2000 + i, answer, position: i + 1, feeds_nothing: !!fn, placed_on: [...placed_on],
      }));
      p.sheets = [...(p.sheets ?? []), { id: 520, name: "Matching", page_id: "77", url: MATCHING_URL, manual: false, matching: true }];
      for (const m of p.mini_puzzles) [m.given_expected, m.given_expected_confirmed] = EXPECTED[m.id];
    });
    this.eachCopy(SWORD, (p) => {
      p.given_answers = [{ id: 3000, answer: "SCIMITAR", position: 1, feeds_nothing: false, placed_on: [] }];
    });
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

  /** The requests that change something (everything but GET). */
  mutations(): Sent[] {
    return this.requests.filter((r) => r.method !== "GET");
  }

  // ---- the page --------------------------------------------------------------------------------

  async attach(page: Page) {
    await page.context().route("**/*", (r) => this.serve(r));
    await page.routeWebSocket(/\/api\/ws\/activity/, (ws) => { this.ws = ws; });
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
    const reply = await this.answer(req.method(), url.pathname, body as Record<string, unknown> | null);
    // As the server does: the service call publishes the board event (WebNotifier, via
    // `@pushes_board()`) before the route returns, so it reaches the page around the reply.
    const key = routeKey(req.method(), url.pathname);
    if (key && PUSHES_BOARD.has(key) && reply.status < 300 && this.ws) await this.pushBoard();
    return r.fulfill({ status: reply.status, contentType: "application/json", body: JSON.stringify(reply.body) });
  }

  private async answer(method: string, p: string, body: Record<string, unknown> | null): Promise<Reply> {
    const key = routeKey(method, p);
    if (key) {
      const i = this.holds.findIndex((h) => h.key === key);
      if (i > -1) {
        const [h] = this.holds.splice(i, 1);
        h.markArrived();
        await h.gate;
      }
      const f = this.failures.get(key)?.shift();
      if (f) return json(f.body, f.status);
    }
    const r = this.route(method, p, body ?? {});
    if (r) return r;
    this.unmocked.push(`${method} ${p}`);
    return json({ error: "not_mocked" }, 404);
  }

  private route(method: string, p: string, b: Record<string, unknown>): Reply | null {
    const fx = buildFixtures();
    let m: RegExpMatchArray | null;
    if (method === "GET") {
      if (p === "/api/auth/site") return json({ name: "Puzzbot", test_instance: false, contact: "" });
      if (p === "/api/auth/me") return json({ authenticated: true, user: fx.me });
      if (p === "/api/hunts") return json(fx.hunts);
      if (p === `/api/hunts/${HUNT_UID}`) return json(this.detail);
      if (p === "/api/guilds") return json({ guilds: fx.guilds });
      if (p === "/api/evidence") return json([]);
      if (/^\/api\/hunts\/[^/]+\/canvases$/.test(p)) return json({ canvases: [] });
      if (/^\/api\/puzzles\/\d+\/images$/.test(p)) return json([]);
      if (/^\/api\/channels\/\d+\/messages$/.test(p)) return json({ messages: [] });
      if (/^\/api\/rollups\/\d+\/answers$/.test(p)) return json({ mode: "round", answers: [] });
      if (/^\/api\/avatars\/\w+\.svg$/.test(p)) return { status: 404, body: {} };
      return null;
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
    if ((m = p.match(/^\/api\/puzzles\/(\d+)\/given_matching\/rebuild$/)) && method === "POST") {
      if (!this.detail.hunt.can_manage) return json({ error: "forbidden" }, 403);
      if ((this.puzzle(+m[1]).given_answers ?? []).length === 0) return json({ error: "no_given_answers" }, 400);
      return json(this.rebuildReply);
    }
    return null;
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
  if (method === "GET") return null;
  if (/\/given\/\d+\/placement$/.test(p)) return "placement";
  if (/\/given\/\d+\/feeds_nothing$/.test(p)) return "feeds_nothing";
  if (/\/given_expected$/.test(p)) return "given_expected";
  if (/\/given_matching\/rebuild$/.test(p)) return "rebuild";
  if (/\/given\/\d+$/.test(p)) return method === "DELETE" ? "remove" : "edit";
  return null;
}
