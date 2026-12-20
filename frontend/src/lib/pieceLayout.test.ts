import { describe, expect, it } from "vitest";
import { PIECE_W, PIECE_W_MIN } from "./pieceEdit";
import { batchPieceWidths, pieceRowPoints, PIECE_GAP } from "./pieceLayout";

describe("batchPieceWidths", () => {
  it("keeps the ratio between pieces: 400 and 800 wide come out 1:2", () => {
    const [a, b] = batchPieceWidths([{ w: 400, h: 300 }, { w: 800, h: 600 }], 5000, 1000);
    expect(b / a).toBeCloseTo(2, 6);
    expect(b).toBeCloseTo(PIECE_W, 6);
  });
  it("one piece is today's size when it fits", () => {
    expect(batchPieceWidths([{ w: 123, h: 50 }], 1000, 1000)).toEqual([PIECE_W]);
  });
  it("a small batch is never bigger than the widest at PIECE_W, whatever the pixel size", () => {
    const [a, b] = batchPieceWidths([{ w: 4000, h: 10 }, { w: 1000, h: 10 }], 5000, 1000);
    expect(a).toBeCloseTo(PIECE_W, 6);
    expect(b).toBeCloseTo(PIECE_W / 4, 6);
  });
  it("30 pieces share the visible width, in order, none under the minimum", () => {
    const sizes = Array.from({ length: 30 }, (_, i) => ({ w: 100 + i * 10, h: 100 }));
    const ws = batchPieceWidths(sizes, 800, 1000);
    expect(ws).toHaveLength(30);
    expect(ws.reduce((s, w) => s + w, 0) * 1000 + PIECE_GAP * 1000 * 29).toBeLessThanOrEqual(800 + 1e-6);
    ws.forEach((w) => expect(w).toBeGreaterThanOrEqual(PIECE_W_MIN));
    for (let i = 1; i < 30; i++) expect(ws[i]).toBeGreaterThan(ws[i - 1]);
  });
  it("empty batch", () => expect(batchPieceWidths([], 800, 1000)).toEqual([]));
});

describe("pieceRowPoints", () => {
  it("a row centred on the point, in order, with a gap and no overlap", () => {
    const pts = pieceRowPoints([0.5, 0.4], [0.1, 0.2]);
    expect(pts[0][1]).toBe(0.4);
    const total = 0.3 + PIECE_GAP;
    expect(pts[0][0]).toBeCloseTo(0.5 - total / 2 + 0.05, 3);
    expect(pts[1][0] - pts[0][0]).toBeCloseTo(0.05 + PIECE_GAP + 0.1, 3);
  });
  it("one piece sits on the centre", () => {
    expect(pieceRowPoints([0.3, 0.6], [0.25])).toEqual([[0.3, 0.6]]);
  });
});
