/** The mark-save hooks are optimistic: the cache changes before the request
 *  goes, and the server's answer settles it. Driven through a real QueryClient
 *  and MutationObserver (no React), with fetch held open so each test can look
 *  at the cache while a save is still in flight — which is the whole point. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MutationObserver, QueryClient, QueryObserver } from "@tanstack/react-query";
import { createMarkOptions, deleteMarkOptions, fetchMarkup, handleMarkupEvent, markupKey, updateMarkOptions } from "./api";
import { pendingToken } from "./lib/markupCache";
import type { ActivityEvent, MediaMark } from "./types";

const mark = (id: number, x = 0.1): MediaMark => ({
  id, media_id: 7, kind: "pen",
  shape: { points: [[x, 0.2], [0.3, 0.4]] },
  style: { colour: "#e03131", width: 0.004, opacity: 1, arrow: false },
  text: null,
});

type Pending = {
  url: string; method: string; body?: BodyInit | null;
  resolve: (status: number, body: unknown, headers?: Record<string, string>) => void;
};
let requests: Pending[];

beforeEach(() => {
  requests = [];
  vi.stubGlobal("document", { cookie: "" });
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => new Promise((done) => {
    requests.push({
      url, method: init?.method ?? "GET", body: init?.body,
      resolve: (status, body, headers) => done(new Response(JSON.stringify(body), { status, headers })),
    });
  }));
});
afterEach(() => vi.unstubAllGlobals());

/** Let queued microtasks (onMutate's await, cache writes) run. */
const flush = () => new Promise((r) => setTimeout(r, 0));

/** A client holding `marks`, with the list watched the way the open editor
 *  watches it — invalidation only refetches a query something is observing. */
function client(marks: MediaMark[]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(markupKey(7), marks);
  new QueryObserver(qc, {
    queryKey: markupKey(7), staleTime: Infinity,
    queryFn: () => fetchMarkup(qc, 7),
  }).subscribe(() => undefined);
  return qc;
}
const ids = (qc: QueryClient) => (qc.getQueryData<MediaMark[]>(markupKey(7)) ?? []).map((m) => m.id);

describe("creating a mark", () => {
  it("is on screen under its pending id before the server answers, then under its real id", async () => {
    const qc = client([mark(1)]);
    const obs = new MutationObserver(qc, createMarkOptions(qc, 7));
    const done = obs.mutate({
      mark: { kind: "pen", points: [[0.5, 0.5], [0.6, 0.6]] }, style: { colour: "#e03131" }, pendingId: -5,
    });
    await flush();
    expect(ids(qc)).toEqual([1, -5]);
    expect(requests.map((r) => r.method)).toEqual(["POST"]);

    requests[0].resolve(201, mark(30, 0.5));
    await done;
    await flush();
    expect(ids(qc)).toEqual([1, 30]);
  });

  it("comes off screen again if the save is refused", async () => {
    const qc = client([mark(1)]);
    const obs = new MutationObserver(qc, createMarkOptions(qc, 7));
    const done = obs.mutate({
      mark: { kind: "pen", points: [[0.5, 0.5], [0.6, 0.6]] }, style: { colour: "#e03131" }, pendingId: -6,
    }).catch(() => undefined);
    await flush();
    expect(ids(qc)).toEqual([1, -6]);
    requests[0].resolve(400, { error: "That mark has no length." });
    await done;
    expect(ids(qc)).toEqual([1]);
  });

  it("sends its pending id as a token, and never refetches the list afterwards", async () => {
    const qc = client([mark(1)]);
    const obs1 = new MutationObserver(qc, createMarkOptions(qc, 7));
    const obs2 = new MutationObserver(qc, createMarkOptions(qc, 7));
    const a = obs1.mutate({ mark: { kind: "pen", points: [[0.1, 0.1], [0.2, 0.2]] }, style: { colour: "#e03131" }, pendingId: -7 });
    const b = obs2.mutate({ mark: { kind: "pen", points: [[0.3, 0.3], [0.4, 0.4]] }, style: { colour: "#e03131" }, pendingId: -8 });
    await flush();
    expect(ids(qc)).toEqual([1, -7, -8]);
    expect(JSON.parse(String(requests[0].body)).client_token).toBe(pendingToken(-7));

    requests[0].resolve(201, mark(31, 0.1));
    requests[1].resolve(201, mark(32, 0.3));
    await Promise.all([a, b]);
    await flush();
    expect(ids(qc)).toEqual([1, 31, 32]);
    expect(requests.filter((r) => r.method === "GET")).toHaveLength(0);
  });

  it("draws once when its own live echo arrives before the POST answers", async () => {
    const qc = client([mark(1)]);
    const obs = new MutationObserver(qc, createMarkOptions(qc, 7));
    const done = obs.mutate({ mark: { kind: "pen", points: [[0.5, 0.5], [0.6, 0.6]] }, style: { colour: "#e03131" }, pendingId: -9 });
    await flush();
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(33, 0.5), client_token: pendingToken(-9) }));
    expect(ids(qc)).toEqual([1, 33]);
    requests[0].resolve(201, mark(33, 0.5));
    await done;
    expect(ids(qc)).toEqual([1, 33]);
  });
});

/** A "markup" event as the activity stream delivers it: a fresh object each
 *  time, like a parsed socket message. */
const markupEvent = (change: Record<string, unknown>): ActivityEvent =>
  ({ type: "markup", uid: "U1", guild_id: 123, media_id: 7, ...change }) as ActivityEvent;

describe("live changes from other solvers", () => {
  it("go straight into the list, with no fetch", async () => {
    const qc = client([mark(1), mark(2)]);
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(3) }));
    handleMarkupEvent(qc, markupEvent({ op: "delete", mark_id: 1 }));
    expect(ids(qc)).toEqual([2, 3]);
    await flush();
    expect(requests).toHaveLength(0);
  });

  it("for another image leave this one alone", () => {
    const qc = client([mark(1)]);
    handleMarkupEvent(qc, { ...markupEvent({ op: "upsert", mark: mark(3) }), media_id: 8 });
    expect(ids(qc)).toEqual([1]);
  });

  it("that arrive while a fetch is in flight survive the fetch's older answer", async () => {
    const qc = client([mark(1)]);
    const fetched = fetchMarkup(qc, 7);
    await flush();
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(3) }));
    handleMarkupEvent(qc, markupEvent({ op: "delete", mark_id: 1 }));
    // The server read the list before either change.
    requests[0].resolve(200, [mark(1), mark(2)]);
    expect((await fetched).map((m) => m.id)).toEqual([2, 3]);
  });

  it("a reconnect refetches, since changes may have been missed while it was down", async () => {
    const qc = client([mark(1)]);
    handleMarkupEvent(qc, { type: "ready" } as ActivityEvent);
    await flush();
    expect(requests.map((r) => `${r.method} ${r.url}`)).toEqual(["GET /api/media/7/markup"]);
  });
});

describe("erasing a mark", () => {
  it("is gone before the server answers", async () => {
    const qc = client([mark(1), mark(2), mark(3)]);
    const obs = new MutationObserver(qc, deleteMarkOptions(qc, 7));
    const done = obs.mutate(2);
    await flush();
    expect(ids(qc)).toEqual([1, 3]);
    requests[0].resolve(200, { ok: true });
    await done;
    expect(ids(qc)).toEqual([1, 3]);
  });

  it("comes back in its old stacking place if the erase is refused", async () => {
    const qc = client([mark(1), mark(2), mark(3)]);
    const obs = new MutationObserver(qc, deleteMarkOptions(qc, 7));
    const done = obs.mutate(2).catch(() => undefined);
    await flush();
    requests[0].resolve(500, { error: "Something went wrong." });
    await done;
    expect(ids(qc)).toEqual([1, 2, 3]);
  });

  it("stays gone if the server says it no longer exists", async () => {
    // Someone else erased it first. Their delete event may already have been
    // applied, so nothing later would take a restored copy off again.
    const qc = client([mark(1), mark(2), mark(3)]);
    const obs = new MutationObserver(qc, deleteMarkOptions(qc, 7));
    const done = obs.mutate(2).catch(() => undefined);
    await flush();
    requests[0].resolve(404, { error: "That mark no longer exists." });
    await done;
    expect(ids(qc)).toEqual([1, 3]);
  });

  it("is not put back twice if a refetch already brought it back", async () => {
    const qc = client([mark(1), mark(2), mark(3)]);
    const obs = new MutationObserver(qc, deleteMarkOptions(qc, 7));
    const done = obs.mutate(2).catch(() => undefined);
    await flush();
    qc.setQueryData(markupKey(7), [mark(1), mark(2), mark(3)]);
    requests[0].resolve(500, { error: "Something went wrong." });
    await done;
    expect(ids(qc)).toEqual([1, 2, 3]);
  });
});

describe("moving a mark", () => {
  it("has its new points before the server answers", async () => {
    const qc = client([mark(1), mark(2)]);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, points: [[0.7, 0.7], [0.8, 0.8]] });
    await flush();
    const list = qc.getQueryData<MediaMark[]>(markupKey(7))!;
    expect(list[1].shape.points).toEqual([[0.7, 0.7], [0.8, 0.8]]);
    expect(list[0]).toEqual(mark(1));
    requests[0].resolve(200, { ...mark(2), shape: { points: [[0.7, 0.7], [0.8, 0.8]] } });
    await done;
  });

  it("goes back where it was if the move is refused", async () => {
    const qc = client([mark(1), mark(2)]);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, points: [[0.7, 0.7], [0.8, 0.8]] }).catch(() => undefined);
    await flush();
    requests[0].resolve(404, { error: "no such mark" });
    await done;
    expect(qc.getQueryData<MediaMark[]>(markupKey(7))![1]).toEqual(mark(2));
  });
});

/** A client whose list came from a fetch the server marked current to change
 *  number `seq` — which is what switches the numbered rules on. */
async function synced(marks: MediaMark[], seq: number) {
  const qc = client([]);
  const fetched = fetchMarkup(qc, 7);
  await flush();
  requests[0].resolve(200, marks, { "X-Markup-Seq": String(seq) });
  qc.setQueryData(markupKey(7), await fetched);
  requests.length = 0;
  return qc;
}
const xs = (qc: QueryClient) => (qc.getQueryData<MediaMark[]>(markupKey(7)) ?? []).map((m) => m.shape.points[0][0]);
const gets = () => requests.filter((r) => r.method === "GET").length;

describe("numbered changes", () => {
  it("the next number is applied with no fetch", async () => {
    const qc = await synced([mark(1)], 50);
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(2), seq: 51 }));
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(3), seq: 52 }));
    await flush();
    expect(ids(qc)).toEqual([1, 2, 3]);
    expect(gets()).toBe(0);
  });

  it("a skipped number means a change was missed: the change is applied and the image refetches", async () => {
    const qc = await synced([mark(1)], 50);
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(3), seq: 52 }));
    expect(ids(qc)).toEqual([1, 3]);
    await flush();
    expect(requests.map((r) => `${r.method} ${r.url}`)).toEqual(["GET /api/media/7/markup"]);
    // The refetch brings the missed mark; later numbers follow on from it.
    requests[0].resolve(200, [mark(1), mark(2), mark(3)], { "X-Markup-Seq": "52" });
    await flush();
    expect(ids(qc)).toEqual([1, 2, 3]);
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(4), seq: 53 }));
    await flush();
    expect(gets()).toBe(1);
  });

  it("a change the fetched list already includes is not applied again", async () => {
    // Queued behind the fetch: an older position for mark 1, and a mark the
    // list no longer has. Neither may undo what the list says.
    const qc = await synced([mark(1, 0.9)], 50);
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(1, 0.1), seq: 49 }));
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(2), seq: 50 }));
    await flush();
    expect(ids(qc)).toEqual([1]);
    expect(xs(qc)).toEqual([0.9]);
    expect(gets()).toBe(0);
  });

  it("only changes numbered after the fetched list are replayed over it", async () => {
    const qc = client([mark(1)]);
    const fetched = fetchMarkup(qc, 7);
    await flush();
    // Both arrive while the fetch is in flight. The list is current to 51, so
    // it already has the erase of mark 2 that change 51 was; 52 is newer.
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(2), seq: 50 }));
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(3), seq: 52 }));
    requests[0].resolve(200, [mark(1)], { "X-Markup-Seq": "51" });
    expect((await fetched).map((m) => m.id)).toEqual([1, 3]);
  });

  it("a save's answer does not undo a later change by someone else", async () => {
    const qc = await synced([mark(1), mark(2)], 50);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, points: [[0.7, 0.7], [0.8, 0.8]] });
    await flush();
    expect(xs(qc)).toEqual([0.1, 0.7]);
    // Mine was change 51; theirs, 52, arrives before my answer does.
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(2, 0.7), seq: 51 }));
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(2, 0.5), seq: 52 }));
    requests[0].resolve(200, { ...mark(2, 0.7), seq: 51 });
    await done;
    expect(xs(qc)).toEqual([0.1, 0.5]);
  });

  it("a save's answer is applied when nothing later has arrived", async () => {
    const qc = await synced([mark(1), mark(2)], 50);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, points: [[0.7, 0.7], [0.8, 0.8]] });
    await flush();
    // The server rounds; its answer, not the guess, is what stays.
    requests[0].resolve(200, { ...mark(2, 0.75), seq: 51 });
    await done;
    expect(xs(qc)).toEqual([0.1, 0.75]);
  });

  it("a refused move does not put the old position back over a later change", async () => {
    const qc = await synced([mark(1), mark(2)], 50);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, points: [[0.7, 0.7], [0.8, 0.8]] }).catch(() => undefined);
    await flush();
    handleMarkupEvent(qc, markupEvent({ op: "upsert", mark: mark(2, 0.5), seq: 51 }));
    requests[0].resolve(500, { error: "Something went wrong." });
    await done;
    expect(xs(qc)).toEqual([0.1, 0.5]);
  });

  it("the server saying it dropped events refetches", async () => {
    const qc = await synced([mark(1)], 50);
    handleMarkupEvent(qc, { type: "resync" } as ActivityEvent);
    await flush();
    expect(requests.map((r) => `${r.method} ${r.url}`)).toEqual(["GET /api/media/7/markup"]);
  });
});

const piece = (id: number, over: Record<string, unknown> = {}): MediaMark => ({
  id, media_id: 7, kind: "piece",
  shape: { points: [[0.5, 0.5]], media: 9, w: 0.2, ar: 1.5, rot: 0, locked: false, ...over },
  style: {},
  text: null,
});

describe("pieces", () => {
  it("a new piece's POST sends the piece fields in mark, and no style fields", async () => {
    const qc = client([]);
    const obs = new MutationObserver(qc, createMarkOptions(qc, 7));
    const done = obs.mutate({
      mark: { kind: "piece", points: [[0.5, 0.5]], media: 9, w: 0.2, ar: 1.5, rot: 0, locked: false },
      style: {}, pendingId: -1,
    });
    await flush();
    const body = JSON.parse(requests[0].body as string);
    expect(body.mark).toEqual({ kind: "piece", points: [[0.5, 0.5]], media: 9, w: 0.2, ar: 1.5, rot: 0, locked: false });
    expect(body.style).toEqual({});
    requests[0].resolve(201, piece(5));
    await done;
    expect(ids(qc)).toEqual([5]);
  });

  it("a pen's POST sends no piece fields", async () => {
    const qc = client([]);
    const obs = new MutationObserver(qc, createMarkOptions(qc, 7));
    const done = obs.mutate({ mark: { kind: "pen", points: [[0.1, 0.1], [0.2, 0.2]] }, style: {}, pendingId: -1 });
    await flush();
    expect(Object.keys(JSON.parse(requests[0].body as string).mark).sort()).toEqual(["kind", "points"]);
    requests[0].resolve(201, mark(5));
    await done;
  });

  it("a PATCH body carries piece, and the cache shows it at once", async () => {
    const qc = client([piece(1), piece(2)]);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, piece: { locked: true } });
    await flush();
    expect(JSON.parse(requests[0].body as string).piece).toEqual({ locked: true });
    const list = qc.getQueryData<MediaMark[]>(markupKey(7))!;
    expect(list[1].shape.locked).toBe(true);
    expect(list[0].shape.locked).toBe(false);
    requests[0].resolve(200, piece(2, { locked: true }));
    await done;
  });

  it("a 409 on PATCH restores the previous shape", async () => {
    const qc = client([piece(1), piece(2)]);
    const obs = new MutationObserver(qc, updateMarkOptions(qc, 7));
    const done = obs.mutate({ markId: 2, points: [[0.9, 0.9]], piece: { w: 0.5 } }).catch((e) => e);
    await flush();
    expect(qc.getQueryData<MediaMark[]>(markupKey(7))![1].shape.w).toBe(0.5);
    requests[0].resolve(409, { error: "That piece is locked." });
    const err = await done;
    expect((err as Error).message).toBe("That piece is locked.");
    expect(qc.getQueryData<MediaMark[]>(markupKey(7))![1]).toEqual(piece(2));
  });

  it("a 409 on DELETE puts the piece back in its place", async () => {
    const qc = client([piece(1), piece(2, { locked: true }), piece(3)]);
    const obs = new MutationObserver(qc, deleteMarkOptions(qc, 7));
    const done = obs.mutate(2).catch((e) => e);
    await flush();
    expect(ids(qc)).toEqual([1, 3]);
    requests[0].resolve(409, { error: "That piece is locked." });
    const err = await done;
    expect((err as Error).message).toBe("That piece is locked.");
    expect(ids(qc)).toEqual([1, 2, 3]);
  });
});
