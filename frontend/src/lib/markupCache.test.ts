import { describe, expect, it } from "vitest";
import type { MediaMark } from "../types";
import { applyMarkupChange, isPendingMark, mergeFetched, nextPendingId, patchMark, pendingMark, pendingToken, replaceMark, withMark, withoutMark } from "./markupCache";

const mark = (id: number, x = 0.1): MediaMark => ({
  id, media_id: 7, kind: "pen",
  shape: { points: [[x, 0.2], [0.3, 0.4]] },
  style: { colour: "#e03131", width: 0.004, opacity: 1, arrow: false },
  text: null,
});

describe("pendingMark", () => {
  it("fills in the style defaults the server would, so it draws the same before and after saving", () => {
    const m = pendingMark(7, -1, { kind: "pen", points: [[0.1, 0.2], [0.3, 0.4]] },
      { colour: "#E03131" });
    expect(m).toEqual({
      id: -1, media_id: 7, kind: "pen",
      shape: { points: [[0.1, 0.2], [0.3, 0.4]] },
      style: { colour: "#e03131", width: 0.004, opacity: 1, arrow: false },
      text: null,
    });
  });

  it("keeps a highlighter's own width and opacity rather than the defaults", () => {
    const m = pendingMark(7, -1, { kind: "pen", points: [[0.1, 0.2], [0.3, 0.4]] },
      { colour: "#e03131", width: 0.012, opacity: 0.35 });
    expect(m.style).toEqual({ colour: "#e03131", width: 0.012, opacity: 0.35, arrow: false });
  });

  it("gives a text mark its size and trimmed text", () => {
    const m = pendingMark(7, -2, { kind: "text", points: [[0.5, 0.5]], text: "  ROT13 ", size: 0.03 },
      { colour: "#1971c2" });
    expect(m.shape).toEqual({ points: [[0.5, 0.5]], size: 0.03 });
    expect(m.text).toBe("ROT13");
  });

  it("gives a stamp its size and symbol", () => {
    const m = pendingMark(7, -3, { kind: "stamp", points: [[0.5, 0.5]], size: 0.04, symbol: "star" },
      { colour: "#000000" });
    expect(m.shape).toEqual({ points: [[0.5, 0.5]], size: 0.04, symbol: "star" });
    expect(m.text).toBeNull();
  });
});

describe("pending ids", () => {
  it("are negative, never repeat, and are the only ids counted as pending", () => {
    const a = nextPendingId();
    const b = nextPendingId();
    expect(a).toBeLessThan(0);
    expect(b).toBeLessThan(0);
    expect(a).not.toBe(b);
    expect(isPendingMark(mark(a))).toBe(true);
    expect(isPendingMark(mark(9))).toBe(false);
  });
});

describe("list edits", () => {
  it("withMark appends, so a new mark draws on top of older ones", () => {
    expect(withMark([mark(1), mark(2)], mark(-1)).map((m) => m.id)).toEqual([1, 2, -1]);
    expect(withMark(undefined, mark(-1)).map((m) => m.id)).toEqual([-1]);
  });

  it("replaceMark swaps the saved mark in where the pending one was, keeping stacking order", () => {
    const saved = { ...mark(30), shape: { points: [[0.9, 0.9], [0.8, 0.8]] as [number, number][] } };
    const out = replaceMark([mark(1), mark(-1), mark(2)], -1, saved);
    expect(out.map((m) => m.id)).toEqual([1, 30, 2]);
    expect(out[1]).toBe(saved);
  });

  it("replaceMark drops the stand-in when the saved mark's live echo got there first", () => {
    expect(replaceMark([mark(1), mark(-1), mark(30)], -1, mark(30)).map((m) => m.id)).toEqual([1, 30]);
  });

  it("replaceMark leaves the list alone when the pending mark is already gone", () => {
    const list = [mark(1), mark(2)];
    expect(replaceMark(list, -1, mark(30)).map((m) => m.id)).toEqual([1, 2]);
  });

  it("withoutMark drops only the named mark", () => {
    expect(withoutMark([mark(1), mark(2), mark(3)], 2).map((m) => m.id)).toEqual([1, 3]);
  });

  it("patchMark merges a piece's z and keeps its other fields", () => {
    const piece = { ...mark(1), kind: "piece" as const, shape: { points: [[0.5, 0.5]] as [number, number][], media: 4, w: 0.2, ar: 1, rot: 0, locked: false } };
    const out = patchMark([piece], 1, { piece: { z: 3 } });
    expect(out[0].shape).toEqual({ ...piece.shape, z: 3 });
  });

  it("patchMark changes only the named mark, and only the parts given", () => {
    const out = patchMark([mark(1), mark(2)], 2, { points: [[0.5, 0.6], [0.7, 0.8]] });
    expect(out[0]).toEqual(mark(1));
    expect(out[1].shape.points).toEqual([[0.5, 0.6], [0.7, 0.8]]);
    expect(out[1].style).toEqual(mark(2).style);
    expect(out[1].text).toBeNull();
  });

  it("patchMark keeps a text mark's size when only its text changes", () => {
    const t: MediaMark = { ...mark(4), kind: "text", shape: { points: [[0.5, 0.5]], size: 0.03 }, text: "old" };
    const [out] = patchMark([t], 4, { text: "  new " });
    expect(out.text).toBe("new");
    expect(out.shape).toEqual({ points: [[0.5, 0.5]], size: 0.03 });
  });

  it("patchMark merges a partial style over the existing one", () => {
    const [out] = patchMark([mark(1)], 1, { style: { colour: "#2F9E44" } });
    expect(out.style).toEqual({ colour: "#2f9e44", width: 0.004, opacity: 1, arrow: false });
  });
});

describe("applyMarkupChange", () => {
  it("adds another solver's new mark on top", () => {
    expect(applyMarkupChange([mark(1)], { op: "upsert", mark: mark(2) }).map((m) => m.id)).toEqual([1, 2]);
  });

  it("replaces a mark it already has, in place (a move or a restyle)", () => {
    const moved = { ...mark(1), shape: { points: [[0.9, 0.9], [0.8, 0.8]] as [number, number][] } };
    const out = applyMarkupChange([mark(1), mark(2)], { op: "upsert", mark: moved });
    expect(out.map((m) => m.id)).toEqual([1, 2]);
    expect(out[0]).toBe(moved);
  });

  it("removes a deleted mark, and ignores a delete for one already gone", () => {
    expect(applyMarkupChange([mark(1), mark(2)], { op: "delete", mark_id: 1 }).map((m) => m.id)).toEqual([2]);
    expect(applyMarkupChange([mark(2)], { op: "delete", mark_id: 1 }).map((m) => m.id)).toEqual([2]);
  });

  it("swaps this tab's own new mark in for its stand-in, in its place, rather than drawing it twice", () => {
    const out = applyMarkupChange([mark(1), mark(-4), mark(2)],
      { op: "upsert", mark: mark(30), client_token: pendingToken(-4) });
    expect(out.map((m) => m.id)).toEqual([1, 30, 2]);
  });

  it("drops the stand-in when the saved mark is already there too", () => {
    const out = applyMarkupChange([mark(1), mark(-4), mark(30)],
      { op: "upsert", mark: mark(30), client_token: pendingToken(-4) });
    expect(out.map((m) => m.id)).toEqual([1, 30]);
  });

  it("leaves another tab's pending ids alone: their token names a different tab", () => {
    const out = applyMarkupChange([mark(1), mark(-4)],
      { op: "upsert", mark: mark(30), client_token: "othertab:-4" });
    expect(out.map((m) => m.id)).toEqual([1, -4, 30]);
  });

  it("is idempotent", () => {
    const change = { op: "upsert" as const, mark: mark(30), client_token: pendingToken(-4) };
    const once = applyMarkupChange([mark(1), mark(-4)], change);
    expect(applyMarkupChange(once, change)).toEqual(once);
  });
});

describe("mergeFetched", () => {
  it("keeps this tab's marks still saving, on top of the fetched list", () => {
    const out = mergeFetched([mark(1), mark(2)], [mark(1), mark(-5)], []);
    expect(out.map((m) => m.id)).toEqual([1, 2, -5]);
  });

  it("re-applies changes that arrived while the fetch was in flight, in order", () => {
    const out = mergeFetched([mark(1), mark(2)], [mark(1), mark(2)], [
      { op: "upsert", mark: mark(3) },
      { op: "delete", mark_id: 1 },
    ]);
    expect(out.map((m) => m.id)).toEqual([2, 3]);
  });

  it("does not double a mark the fetch already had", () => {
    const out = mergeFetched([mark(1), mark(3)], [mark(1)], [{ op: "upsert", mark: mark(3) }]);
    expect(out.map((m) => m.id)).toEqual([1, 3]);
  });
});

const piece = (id: number, over: Partial<NonNullable<MediaMark["shape"]>> = {}): MediaMark => ({
  id, media_id: 7, kind: "piece",
  shape: { points: [[0.5, 0.5]], media: 9, w: 0.2, ar: 1.5, rot: 0, locked: false, ...over },
  style: {},
  text: null,
});

describe("pieces", () => {
  it("pendingMark carries the piece fields in shape and an empty style", () => {
    const m = pendingMark(7, -1,
      { kind: "piece", points: [[0.4, 0.6]], media: 9, w: 0.2, ar: 1.5, rot: 90, locked: false }, {});
    expect(m.shape).toEqual({ points: [[0.4, 0.6]], media: 9, w: 0.2, ar: 1.5, rot: 90, locked: false });
    expect(m.style).toEqual({});
    expect(m.text).toBeNull();
  });

  it("patchMark locking a piece sets locked and leaves w alone", () => {
    const out = patchMark([piece(1)], 1, { piece: { locked: true } });
    expect(out[0].shape.locked).toBe(true);
    expect(out[0].shape.w).toBe(0.2);
    expect(out[0].shape.points).toEqual([[0.5, 0.5]]);
  });

  it("patchMark updates the piece's width and its points together", () => {
    const out = patchMark([piece(1)], 1, { piece: { w: 0.3 }, points: [[0.1, 0.2]] });
    expect(out[0].shape).toEqual({ points: [[0.1, 0.2]], media: 9, w: 0.3, ar: 1.5, rot: 0, locked: false });
  });

  it("patchMark changes only the targeted piece", () => {
    const list = [piece(1), piece(2)];
    const out = patchMark(list, 2, { piece: { rot: 180, locked: true } });
    expect(out[0]).toEqual(piece(1));
    expect(out[1].shape.rot).toBe(180);
    expect(out[1].shape.locked).toBe(true);
    expect(out[1].shape.w).toBe(0.2);
  });

  it("patchMark leaves a piece's empty style alone", () => {
    expect(patchMark([piece(1)], 1, { piece: { w: 0.4 } })[0].style).toEqual({});
  });

  it("patchMark keeps a mark's shape object when the patch doesn't touch it", () => {
    const list = [piece(1)];
    expect(patchMark(list, 1, { text: "x" })[0].shape).toBe(list[0].shape);
  });
});
