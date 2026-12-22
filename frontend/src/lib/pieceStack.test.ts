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
  it("uses the rotated rectangle, not its unrotated box", () => {
    // A 45-degree diamond reaches 0.141 along the axes but only 0.1 along the diagonals.
    const a = piece(1, 0.5, 0.5, undefined, { rot: 45 });
    const small = (id: number, x: number, y: number) => piece(id, x, y, undefined, { w: 0.02 });
    expect(overlaps(a, small(2, 0.63, 0.5), W, H)).toBe(true); // past the unrotated box, in the diamond's tip
    expect(overlaps(a, small(3, 0.6, 0.6), W, H)).toBe(false); // in the unrotated box's corner, outside the diamond
  });
});

describe("zForward / zBackward", () => {
  // 1 at the bottom, 2 overlapping it, 3 far away, 4 overlapping both, all with z.
  const marks = [piece(1, 0.3, 0.3, 0), piece(2, 0.4, 0.3, 1), piece(3, 0.9, 0.9, 2), piece(4, 0.35, 0.35, 3)];
  it("steps past the next overlapping piece, skipping ones elsewhere", () => {
    expect(zForward(marks, 2, W, H)).toBe(4); // 3 is skipped; 4 is the top, so its z + 1
    expect(zForward(marks, 1, W, H)).toBe(1.5); // between 2 (1) and the piece above it (3 at 2)
  });
  it("lands strictly between the neighbours so the order really changes", () => {
    const z = zForward(marks, 1, W, H) as number;
    const after = marks.map((m) => (m.id === 1 ? piece(1, 0.3, 0.3, z) : m));
    expect(ids(stackOrder(after))).toEqual([2, 1, 3, 4]);
  });
  it("goes backward the same way, mirrored", () => {
    expect(zBackward(marks, 4, W, H)).toBe(0.5); // past 2 (z 1), 3 is not overlapped; between 2 and 1
    expect(zBackward(marks, 2, W, H)).toBe(-1); // past 1, the bottom: its z - 1
  });
  it("is null when nothing overlaps in that direction", () => {
    expect(zForward(marks, 4, W, H)).toBeNull();
    expect(zBackward(marks, 1, W, H)).toBeNull();
    expect(zForward(marks, 3, W, H)).toBeNull(); // overlaps nothing at all
    expect(zBackward(marks, 3, W, H)).toBeNull();
    expect(zForward(marks, 99, W, H)).toBeNull();
  });
  it("works on pieces with no z, past a tied group, changing only the one step", () => {
    const legacy = [piece(1, 0.3, 0.3), piece(2, 0.35, 0.3), piece(3, 0.4, 0.3)];
    const z = zForward(legacy, 1, W, H) as number; // past 2 only? 3 is tied with 2 at 0
    expect(z).toBeGreaterThan(0);
    const after = legacy.map((m) => (m.id === 1 ? piece(1, 0.3, 0.3, z) : m));
    expect(ids(stackOrder(after)).indexOf(1)).toBeGreaterThan(ids(stackOrder(after)).indexOf(2));
  });
});

describe("zToFront / zToBack", () => {
  const marks = [piece(1, 0.1, 0.1, 0), piece(2, 0.8, 0.8, 4), piece(3, 0.5, 0.5, -2)];
  it("goes above or below every piece, overlapping or not", () => {
    expect(zToFront(marks, 3)).toBe(5);
    expect(zToBack(marks, 2)).toBe(-3);
  });
  it("is null for the piece already on top or at the bottom", () => {
    expect(zToFront(marks, 2)).toBeNull();
    expect(zToBack(marks, 3)).toBeNull();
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
