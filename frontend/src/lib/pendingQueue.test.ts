import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { QueryClient } from "@tanstack/react-query";
import { PendingQueue, STALE_BOARD_WARNING, refetchFresh, watchFreshData, type QueueDeps } from "./pendingQueue";
import type { PendingOp } from "./matching";

function deferred<T = void>() {
  let resolve!: (v?: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res as (v?: T) => void; reject = rej; });
  return { promise, resolve, reject };
}
const flush = async () => { for (let i = 0; i < 10; i++) await Promise.resolve(); };

const op = (answerId: number): PendingOp => ({ kind: "clearAnswer", puzzleId: 1, answerId });

function setup() {
  const sends: ReturnType<typeof deferred<{ sheet_warning?: string }>>[] = [];
  const refetches: ReturnType<typeof deferred<boolean>>[] = [];
  const sent: PendingOp[] = [];
  const deps = {
    send: vi.fn((o: PendingOp) => { sent.push(o); const d = deferred<{ sheet_warning?: string }>(); sends.push(d); return d.promise; }),
    refetch: vi.fn(() => { const d = deferred<boolean>(); refetches.push(d); return d.promise; }),
    onChange: vi.fn(),
    onError: vi.fn(),
    onWarning: vi.fn(),
  } satisfies QueueDeps;
  return { q: new PendingQueue(deps), deps, sends, refetches, sent };
}

describe("PendingQueue", () => {
  it("does not send the second op before the first resolves", async () => {
    const { q, sends, sent } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    expect(sent.map((o) => (o as { answerId: number }).answerId)).toEqual([1]);
    sends[0].resolve({});
    await flush();
    expect(sent).toHaveLength(2);
  });

  it("a refetch resolving between ops leaves the second in ops; the first leaves only after its own refetch", async () => {
    const { q, sends, refetches } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].resolve({});
    await flush();
    expect(q.ops).toHaveLength(2); // request done, refetch pending
    refetches[0].resolve(true);
    await flush();
    expect(q.ops).toEqual([op(2)]);
    sends[1].resolve({});
    await flush();
    expect(q.ops).toEqual([op(2)]);
    refetches[1].resolve(true);
    await flush();
    expect(q.ops).toEqual([]);
  });

  it("drops a failed op, reports once, and sends the next", async () => {
    const { q, deps, sends, sent } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].reject(new ApiError("nope", "x", 400));
    await flush();
    expect(deps.onError).toHaveBeenCalledTimes(1);
    expect(deps.onError).toHaveBeenCalledWith(op(1), "nope");
    expect(sent).toHaveLength(2);
    expect(q.ops).toEqual([op(2)]);
  });

  it("reports non-ApiError failures via String(err)", async () => {
    const { q, deps, sends } = setup();
    q.enqueue(op(1));
    await flush();
    sends[0].reject(new Error("boom"));
    await flush();
    expect(deps.onError).toHaveBeenCalledWith(op(1), "Error: boom");
  });

  it("forwards sheet_warning", async () => {
    const { q, deps, sends } = setup();
    q.enqueue(op(1));
    await flush();
    sends[0].resolve({ sheet_warning: "sheet slow" });
    await flush();
    expect(deps.onWarning).toHaveBeenCalledWith("sheet slow");
  });

  // Review F1: this used to assert the op was removed on a rejected refetch, which dropped the
  // overlay and showed the old cached assignment as if the change were undone. A failed reload
  // now keeps the op; the queue still moves on to the next.
  it("a rejected refetch keeps the op, warns, and continues", async () => {
    const { q, deps, sends, refetches, sent } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].resolve({});
    await flush();
    refetches[0].reject(new Error("net"));
    await flush();
    expect(q.ops).toEqual([op(1), op(2)]);
    expect(sent).toHaveLength(2);
    expect(deps.onWarning).toHaveBeenCalledWith(STALE_BOARD_WARNING);
  });

  it("retires only after fresh data", async () => {
    const { q, deps, sends, refetches } = setup();
    q.enqueue(op(1));
    await flush();
    sends[0].resolve({});
    await flush();
    expect(q.ops).toEqual([op(1)]);
    refetches[0].resolve(true);
    await flush();
    expect(q.ops).toEqual([]);
    expect(deps.onWarning).not.toHaveBeenCalled();
  });

  it("keeps the overlay on a failed refetch", async () => {
    const { q, deps, sends, refetches } = setup();
    q.enqueue(op(1));
    await flush();
    sends[0].resolve({});
    await flush();
    refetches[0].resolve(false); // refetchQueries does not reject on a failed fetch
    await flush();
    expect(q.ops).toEqual([op(1)]);
    expect(deps.onWarning).toHaveBeenCalledTimes(1);
    expect(deps.onWarning).toHaveBeenCalledWith(STALE_BOARD_WARNING);
    // Later fresh data (the 30 s poll) retires it.
    q.dataRefreshed();
    expect(q.ops).toEqual([]);
  });

  it("fresh data from the next op's reload also retires an op whose reload failed", async () => {
    const { q, sends, refetches } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].resolve({});
    await flush();
    refetches[0].resolve(false);
    await flush();
    sends[1].resolve({});
    await flush();
    refetches[1].resolve(true);
    await flush();
    expect(q.ops).toEqual([]);
  });

  it("fresh data retires an op whose reload failed, not one still waiting for its own reload", async () => {
    const { q, sends, refetches } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].resolve({});
    await flush();
    refetches[0].resolve(false);
    await flush();
    sends[1].resolve({});
    await flush();
    // op 2's reload is still out; a poll landing now may have started before its response.
    q.dataRefreshed();
    expect(q.ops).toEqual([op(2)]);
  });

  it("ops returns a copy and onChange fires on changes", async () => {
    const { q, deps } = setup();
    q.enqueue(op(1));
    q.ops.pop();
    expect(q.ops).toHaveLength(1);
    expect(deps.onChange).toHaveBeenCalledWith([op(1)]);
  });

  it("processes ops enqueued while running", async () => {
    const { q, sends, refetches, sent } = setup();
    q.enqueue(op(1));
    await flush();
    sends[0].resolve({});
    await flush();
    q.enqueue(op(2));
    await flush();
    refetches[0].resolve(true);
    await flush();
    expect(sent).toHaveLength(2);
  });

  it("an older refetch resolving (cancelled by a newer one) clears nothing", async () => {
    const { q, sends, refetches } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].resolve({});
    await flush();
    sends[1].resolve({});
    await flush();
    expect(refetches).toHaveLength(2);
    refetches[0].resolve(true);
    await flush();
    expect(q.ops).toEqual([op(1), op(2)]);
    refetches[1].resolve(true);
    await flush();
    expect(q.ops).toEqual([]);
  });
});

describe("refetchFresh / watchFreshData (against a real QueryClient)", () => {
  const KEY = ["hunt", "U1"];
  // A 2 ms fetch, so dataUpdatedAt (milliseconds) moves past the previous fetch's.
  const slow = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(v), 2));
  const client = () => ({ qc: new QueryClient({ defaultOptions: { queries: { retry: false } } }) });

  it("true when the reload brought new data", async () => {
    let n = 0;
    const { qc } = client();
    await qc.fetchQuery({ queryKey: KEY, queryFn: () => slow(++n) });
    qc.getQueryCache().find({ queryKey: KEY })!.setOptions({ queryKey: KEY, queryFn: () => slow(++n) });
    expect(await refetchFresh(qc, KEY)).toBe(true);
  });

  it("false when the reload failed (refetchQueries itself resolves)", async () => {
    const { qc } = client();
    await qc.fetchQuery({ queryKey: KEY, queryFn: () => slow(1) });
    qc.getQueryCache().find({ queryKey: KEY })!.setOptions({
      queryKey: KEY, queryFn: () => slow(null).then(() => { throw new Error("net"); }),
    });
    expect(await refetchFresh(qc, KEY)).toBe(false);
  });

  it("true when two board pushes in a row take over the reload before data lands", async () => {
    // Each server "board" event invalidates the query, cancelling the running fetch. A reload
    // taken over once waits for the newer fetch; taken over twice, it used to settle early with
    // nothing fresh, and the panel warned "Couldn't reload the board" (user, 2026-12-09).
    let n = 0;
    const { qc } = client();
    await qc.fetchQuery({ queryKey: KEY, queryFn: () => slow(++n) });
    qc.getQueryCache().find({ queryKey: KEY })!.setOptions({ queryKey: KEY, queryFn: () => slow(++n) });
    const fresh = refetchFresh(qc, KEY);
    void qc.refetchQueries({ queryKey: KEY });   // first push
    await flush();                                // ...the reload now waits on that fetch
    void qc.refetchQueries({ queryKey: KEY });   // second push, a moment later
    expect(await fresh).toBe(true);
  });

  it("watchFreshData fires on a fetched success for that key only, not on setQueryData", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const seen = vi.fn();
    watchFreshData(qc, KEY, seen);
    qc.setQueryData(KEY, 5);
    await qc.fetchQuery({ queryKey: ["hunt", "OTHER"], queryFn: () => slow(1) });
    expect(seen).not.toHaveBeenCalled();
    await qc.fetchQuery({ queryKey: KEY, queryFn: () => slow(2), staleTime: 0 });
    expect(seen).toHaveBeenCalledTimes(1);
  });
});
