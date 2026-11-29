import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { PendingQueue, type QueueDeps } from "./pendingQueue";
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
  const refetches: ReturnType<typeof deferred<void>>[] = [];
  const sent: PendingOp[] = [];
  const deps = {
    send: vi.fn((o: PendingOp) => { sent.push(o); const d = deferred<{ sheet_warning?: string }>(); sends.push(d); return d.promise; }),
    refetch: vi.fn(() => { const d = deferred<void>(); refetches.push(d); return d.promise; }),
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
    refetches[0].resolve();
    await flush();
    expect(q.ops).toEqual([op(2)]);
    sends[1].resolve({});
    await flush();
    expect(q.ops).toEqual([op(2)]);
    refetches[1].resolve();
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

  it("a rejected refetch still removes the op and continues", async () => {
    const { q, sends, refetches, sent } = setup();
    q.enqueue(op(1)); q.enqueue(op(2));
    await flush();
    sends[0].resolve({});
    await flush();
    refetches[0].reject(new Error("net"));
    await flush();
    expect(q.ops).toEqual([op(2)]);
    expect(sent).toHaveLength(2);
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
    refetches[0].resolve();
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
    refetches[0].resolve();
    await flush();
    expect(q.ops).toEqual([op(1), op(2)]);
    refetches[1].resolve();
    await flush();
    expect(q.ops).toEqual([]);
  });
});
