import { describe, expect, it } from "vitest";
import type { MediaMark } from "../types";
import { piecesUnder } from "./pieces";
import { newPieceZs, overlaps, stackOrder, zBackward, zForward, zToBack, zToFront } from "./pieceStack";

const W = 1000, H = 1000;
const piece = (id: number, x: number, y: number, z?: number, over: Partial<MediaMark["shape"]> = {}): MediaMark => ({
  id, media_id: 1, kind: "piece", style: {}, text: null,
  shape: { points: [[x, y]], media: 5, w: 0.2, ar: 1, rot: 0, locked: false, ...(z != null ? { z } : {}), ...over },
});
const ids = (ms: MediaMark[]) => ms.map((m) => m.id);

describe("stackOrder", () => {
  it("is ascending z, with ties and missing z in stored order", () => {
    const marks = [piece(1, 0.1, 0.1, 5), piece(2, 0.2, 0.2), piece(3, 0.3, 0.3, -1), piece(4, 0.4, 0.4)];
    expect(ids(stackOrder(marks))).toEqual([3, 2, 4, 1]);
  });
  it("is stored order when no piece has a z, and ignores non-pieces", () => {
    const pen: MediaMark = { id: 9, media_id: 1, kind: "pen", shape: { points: [[0, 0]] }, style: {} as never, text: null };
    expect(ids(piecesUnder([piece(3, 0, 0), pen, piece(1, 0, 0), piece(2, 0, 0)]))).toEqual([3, 1, 2]);
  });
});

describe("overlaps", () => {
  it("is true for rectangles that share area and false for apart or merely touching", () => {
    expect(overlaps(piece(1, 0.5, 0.5), piece(2, 0.6, 0.5), W, H)).toBe(true);
    expect(overlaps(piece(1, 0.2, 0.2), piece(2, 0.8, 0.8), W, H)).toBe(false);
    expect(overlaps(piece(1, 0.5, 0.5), piece(2, 0.7, 0.5), W, H)).toBe(false); // edge to edge
  });
  it("keeps width and height apart on a board that is not square", () => {
    // On 2000 x 1000 a piece of w 0.2 and ar 1 is 400 x 400 px. 300 px apart vertically they overlap
    // (0.3 x 1000); a width/height mix-up would size it 200 px and call them apart.
    expect(overlaps(piece(1, 0.5, 0.5), piece(2, 0.5, 0.8), 2000, 1000)).toBe(true);
    expect(overlaps(piece(1, 0.5, 0.5), piece(2, 0.5, 0.9), 2000, 1000)).toBe(false); // 400 px: touching
    expect(overlaps(piece(1, 0.5, 0.5), piece(2, 0.8, 0.5), 2000, 1000)).toBe(false); // 600 px apart
  });
  it("uses the rotated rectangle, not its unrotated box", () => {
    // A 45-degree diamond reaches 0.141 along the axes but only 0.1 along the diagonals.
    const a = piece(1, 0.5, 0.5, undefined, { rot: 45 });
    const small = (id: number, x: number, y: number) => piece(id, x, y, undefined, { w: 0.02 });
    expect(overlaps(a, small(2, 0.63, 0.5), W, H)).toBe(true); // past the unrotated box, in the diamond's tip
    expect(overlaps(a, small(3, 0.6, 0.6), W, H)).toBe(false); // in the unrotated box's corner, outside the diamond
  });
});

/** The stack's ids, bottom first, after saving `plan`. */
const after = (marks: MediaMark[], plan: { id: number; z: number }[] | null) => {
  const z = new Map((plan ?? []).map((p) => [p.id, p.z]));
  return ids(stackOrder(marks.map((m) => (z.has(m.id) ? { ...m, shape: { ...m.shape, z: z.get(m.id) } } : m))));
};

describe("zForward / zBackward", () => {
  // 1 at the bottom, 2 overlapping it, 3 far away, 4 overlapping both, all with z.
  const marks = [piece(1, 0.3, 0.3, 0), piece(2, 0.4, 0.3, 1), piece(3, 0.9, 0.9, 2), piece(4, 0.35, 0.35, 3)];
  it("steps past the next overlapping piece, skipping ones elsewhere, with a single save", () => {
    expect(zForward(marks, 2, W, H)).toEqual([{ id: 2, z: 4 }]); // 3 is skipped; 4 is the top
    expect(zForward(marks, 1, W, H)).toEqual([{ id: 1, z: 1.5 }]); // between 2 and the piece above it
    expect(after(marks, zForward(marks, 1, W, H))).toEqual([2, 1, 3, 4]);
  });
  it("goes backward the same way, mirrored", () => {
    expect(zBackward(marks, 4, W, H)).toEqual([{ id: 4, z: 0.5 }]);
    expect(zBackward(marks, 2, W, H)).toEqual([{ id: 2, z: -1 }]);
    expect(after(marks, zBackward(marks, 4, W, H))).toEqual([1, 4, 2, 3]);
  });
  it("is null when nothing overlaps in that direction", () => {
    expect(zForward(marks, 4, W, H)).toBeNull();
    expect(zBackward(marks, 1, W, H)).toBeNull();
    expect(zForward(marks, 3, W, H)).toBeNull(); // overlaps nothing at all
    expect(zBackward(marks, 3, W, H)).toBeNull();
    expect(zForward(marks, 99, W, H)).toBeNull();
  });
});

describe("boards whose pieces tie (none has a z)", () => {
  const legacy = () => [piece(1, 0.3, 0.3), piece(2, 0.32, 0.3), piece(3, 0.34, 0.3), piece(4, 0.36, 0.3)];
  it("Forward on the bottom piece moves it exactly one place", () => {
    const m = legacy();
    expect(after(m, zForward(m, 1, W, H))).toEqual([2, 1, 3, 4]);
    expect(after(m, zForward(m, 2, W, H))).toEqual([1, 3, 2, 4]);
  });
  it("Backward on the top piece moves it exactly one place", () => {
    const m = legacy();
    expect(after(m, zBackward(m, 4, W, H))).toEqual([1, 2, 4, 3]);
  });
  it("To front and To back put it past every piece", () => {
    const m = legacy();
    expect(after(m, zToFront(m, 1))).toEqual([2, 3, 4, 1]);
    expect(after(m, zToBack(m, 4))).toEqual([4, 1, 2, 3]);
  });
  it("renumbers only around a locked piece, whose z is never saved", () => {
    const m = legacy();
    m[1] = piece(2, 0.32, 0.3, 0, { locked: true });
    const plan = zForward(m, 1, W, H);
    expect(after(m, plan)).toEqual([2, 1, 3, 4]);
    expect(plan!.some((p) => p.id === 2)).toBe(false);
    // And when the locked piece has a real z, the others are spread around it.
    const n = [piece(1, 0.3, 0.3), piece(2, 0.32, 0.3, 5, { locked: true }), piece(3, 0.34, 0.3), piece(4, 0.36, 0.3, 9)];
    const p2 = zForward(n, 3, W, H);
    expect(after(n, p2)).toEqual([1, 2, 3, 4]); // stack was 1, 3, 2(locked, z 5), 4
    expect(p2!.some((p) => p.id === 2)).toBe(false);
  });
  it("is unavailable when it would have to split two tied locked pieces", () => {
    const m = [piece(1, 0.3, 0.3, undefined, { locked: true }), piece(2, 0.32, 0.3), piece(3, 0.34, 0.3, undefined, { locked: true }), piece(4, 0.36, 0.3)];
    expect(zBackward(m, 4, W, H)).toBeNull(); // would have to sit between 1 and 3, both at z 0
  });
  it("works on a mixed board, some with z and some without", () => {
    const m = [piece(1, 0.3, 0.3), piece(2, 0.32, 0.3, 2), piece(3, 0.34, 0.3), piece(4, 0.36, 0.3, 2)];
    // stack: 1, 3 (z 0, stored order), then 2, 4 (z 2)
    expect(ids(stackOrder(m))).toEqual([1, 3, 2, 4]);
    expect(after(m, zForward(m, 1, W, H))).toEqual([3, 1, 2, 4]);
    expect(after(m, zForward(m, 3, W, H))).toEqual([1, 2, 3, 4]);
    expect(after(m, zBackward(m, 4, W, H))).toEqual([1, 3, 4, 2]);
  });
});

describe("zToFront / zToBack", () => {
  const marks = [piece(1, 0.1, 0.1, 0), piece(2, 0.8, 0.8, 4), piece(3, 0.5, 0.5, -2)];
  it("goes above or below every piece, overlapping or not", () => {
    expect(zToFront(marks, 3)).toEqual([{ id: 3, z: 5 }]);
    expect(zToBack(marks, 2)).toEqual([{ id: 2, z: -3 }]);
  });
  it("is null for the piece already on top or at the bottom, or locked", () => {
    expect(zToFront(marks, 2)).toBeNull();
    expect(zToBack(marks, 3)).toBeNull();
    expect(zToFront([piece(1, 0.1, 0.1, 0, { locked: true }), piece(2, 0.8, 0.8, 4)], 1)).toBeNull();
  });
});

describe("newPieceZs", () => {
  it("gives the first piece of an empty board none, then each one more than the last", () => {
    expect(newPieceZs([], 3)).toEqual([undefined, 1, 2]);
  });
  it("puts new pieces above everything already there, in creation order", () => {
    expect(newPieceZs([piece(1, 0, 0, 7), piece(2, 0, 0, -3)], 2)).toEqual([8, 9]);
    expect(newPieceZs([piece(1, 0, 0)], 1)).toEqual([1]);
  });
});
