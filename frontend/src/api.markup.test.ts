/** The mark-save hooks are optimistic: the cache changes before the request
 *  goes, and the server's answer settles it. Driven through a real QueryClient
 *  and MutationObserver (no React), with fetch held open so each test can look
 *  at the cache while a save is still in flight — which is the whole point. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MutationObserver, QueryClient, QueryObserver } from "@tanstack/react-query";
import { createMarkOptions, deleteMarkOptions, markupKey, updateMarkOptions } from "./api";
import type { MediaMark } from "./types";

const mark = (id: number, x = 0.1): MediaMark => ({
  id, media_id: 7, kind: "pen",
  shape: { points: [[x, 0.2], [0.3, 0.4]] },
  style: { colour: "#e03131", width: 0.004, opacity: 1, arrow: false },
  text: null,
});

type Pending = { url: string; method: string; resolve: (status: number, body: unknown) => void };
let requests: Pending[];

beforeEach(() => {
  requests = [];
  vi.stubGlobal("document", { cookie: "" });
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => new Promise((done) => {
    requests.push({
      url, method: init?.method ?? "GET",
      resolve: (status, body) => done(new Response(JSON.stringify(body), { status })),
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
    queryFn: () => fetch("/api/media/7/markup").then((r) => r.json()),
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

  it("does not refetch while a later save is still pending, so that mark cannot blink out", async () => {
    const qc = client([mark(1)]);
    const obs1 = new MutationObserver(qc, createMarkOptions(qc, 7));
    const obs2 = new MutationObserver(qc, createMarkOptions(qc, 7));
    const a = obs1.mutate({ mark: { kind: "pen", points: [[0.1, 0.1], [0.2, 0.2]] }, style: { colour: "#e03131" }, pendingId: -7 });
    const b = obs2.mutate({ mark: { kind: "pen", points: [[0.3, 0.3], [0.4, 0.4]] }, style: { colour: "#e03131" }, pendingId: -8 });
    await flush();
    expect(ids(qc)).toEqual([1, -7, -8]);

    // The first save lands while the second is still in flight: no GET yet.
    requests[0].resolve(201, mark(31, 0.1));
    await a;
    await flush();
    expect(requests.filter((r) => r.method === "GET")).toHaveLength(0);
    expect(ids(qc)).toEqual([1, 31, -8]);

    // The last one to land is what refetches.
    requests[1].resolve(201, mark(32, 0.3));
    await b;
    await flush();
    expect(ids(qc)).toEqual([1, 31, 32]);
    expect(requests.filter((r) => r.method === "GET").map((r) => r.url)).toEqual(["/api/media/7/markup"]);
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
    requests[0].resolve(404, { error: "That mark no longer exists." });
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
