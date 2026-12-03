import { describe, expect, it, vi } from "vitest";
import { trackInToast, type ToastSink } from "./progressToast";

const sink = () => ({ progress: vi.fn(), done: vi.fn(), hide: vi.fn(), error: vi.fn() }) satisfies ToastSink;

describe("trackInToast", () => {
  it("shows progress, then turns the same toast into the result, and returns the data", async () => {
    const s = sink();
    const data = await trackInToast(
      { pending: "Deleting…", run: async () => ({ n: 2 }), done: (d) => ({ message: `Deleted ${d.n}` }), failed: (r) => r },
      s,
    );
    expect(data).toEqual({ n: 2 });
    const id = s.progress.mock.calls[0][0];
    expect(s.progress).toHaveBeenCalledWith(id, "Deleting…");
    expect(s.done).toHaveBeenCalledWith(id, "Deleted 2", "green", 4000);
    expect(s.hide).not.toHaveBeenCalled();
    expect(s.error).not.toHaveBeenCalled();
  });

  it("uses the colour and duration the result asks for", async () => {
    const s = sink();
    await trackInToast(
      { pending: "p", run: async () => 1, done: () => ({ message: "partly", color: "yellow", autoClose: 10000 }), failed: (r) => r },
      s,
    );
    expect(s.done.mock.calls[0].slice(1)).toEqual(["partly", "yellow", 10000]);
  });

  it("shows nothing as done before the action finishes", async () => {
    const s = sink();
    let finish!: (v: number) => void;
    const running = trackInToast(
      { pending: "p", run: () => new Promise<number>((r) => { finish = r; }), done: () => ({ message: "d" }), failed: (r) => r },
      s,
    );
    await Promise.resolve();
    expect(s.progress).toHaveBeenCalledTimes(1);
    expect(s.done).not.toHaveBeenCalled();
    finish(1);
    await running;
    expect(s.done).toHaveBeenCalledTimes(1);
  });

  it("replaces the progress toast with the worded reason on failure", async () => {
    const s = sink();
    const err = new Error("Discord is busy");
    const failed = vi.fn((reason: string) => `Couldn't delete "X": ${reason}`);
    const data = await trackInToast(
      { pending: "p", run: () => Promise.reject(err), done: () => ({ message: "d" }), failed },
      s,
    );
    expect(data).toBeUndefined();
    expect(s.hide).toHaveBeenCalledWith(s.progress.mock.calls[0][0]);
    expect(s.done).not.toHaveBeenCalled();
    expect(failed).toHaveBeenCalledWith("Discord is busy", err);
    expect((s.error.mock.calls[0][0] as Error).message).toBe(`Couldn't delete "X": Discord is busy`);
  });

  it("shows no error toast when the caller dealt with the failure", async () => {
    const s = sink();
    await trackInToast(
      { pending: "p", run: () => Promise.reject(new Error("x")), done: () => ({ message: "d" }), failed: () => null },
      s,
    );
    expect(s.hide).toHaveBeenCalledTimes(1);
    expect(s.error).not.toHaveBeenCalled();
  });

  it("gives each action its own toast", async () => {
    const s = sink();
    const t = { pending: "p", run: async () => 1, done: () => ({ message: "d" }), failed: (r: string) => r };
    await trackInToast(t, s);
    await trackInToast(t, s);
    expect(s.progress.mock.calls[0][0]).not.toBe(s.progress.mock.calls[1][0]);
  });
});
