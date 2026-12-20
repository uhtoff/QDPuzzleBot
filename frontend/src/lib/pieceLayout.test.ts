import { describe, expect, it } from "vitest";
import { MARKUP_MARGIN } from "./canvasMath";
import { PIECE_W, PIECE_W_MIN } from "./pieceEdit";
import { layoutPieceBatch } from "./pieceLayout";

const BW = 2000, BH = 1500;
const whole = { left: 0, top: 0, right: 1, bottom: 1 };
const rects = (sizes: { w: number; h: number }[], r: ReturnType<typeof layoutPieceBatch>) =>
  sizes.map((s, i) => {
    const w = r.widths[i] * BW, h = w * (s.h / s.w);
    return { l: r.points[i][0] * BW - w / 2, t: r.points[i][1] * BH - h / 2, r: r.points[i][0] * BW + w / 2, b: r.points[i][1] * BH + h / 2 };
  });
const overlap = (a: { l: number; t: number; r: number; b: number }, b: { l: number; t: number; r: number; b: number }) =>
  a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;

describe("layoutPieceBatch", () => {
  it("keeps the ratio between pieces: 400 and 800 wide come out 1:2, the widest at PIECE_W", () => {
    const { widths } = layoutPieceBatch([{ w: 400, h: 300 }, { w: 800, h: 600 }], whole, BW, BH);
    expect(widths[1] / widths[0]).toBeCloseTo(2, 2);
    expect(widths[1]).toBeCloseTo(PIECE_W, 3);
  });
  it("one piece is PIECE_W and sits in the middle of the view", () => {
    const r = layoutPieceBatch([{ w: 123, h: 50 }], { left: 0.2, top: 0.2, right: 0.6, bottom: 0.8 }, BW, BH);
    expect(r.widths).toEqual([PIECE_W]);
    expect(r.points).toEqual([[0.4, 0.5]]);
  });
  const similar = Array.from({ length: 30 }, (_, i) => ({ w: 800 + (i % 3) * 100, h: 600 }));
  it("30 pieces: a usable size, ratios kept, inside the view, none overlapping, in order", () => {
    const view = { left: 0.2, top: 0.2, right: 0.7, bottom: 0.7 };
    const r = layoutPieceBatch(similar, view, BW, BH);
    expect(Math.min(...r.widths)).toBeGreaterThan(0.03);
    expect(Math.max(...r.widths)).toBeLessThanOrEqual(PIECE_W + 1e-9);
    expect(r.widths[1] / r.widths[0]).toBeCloseTo(900 / 800, 2);
    const rs = rects(similar, r);
    rs.forEach((q) => {
      expect(q.l).toBeGreaterThanOrEqual(view.left * BW - 1); expect(q.r).toBeLessThanOrEqual(view.right * BW + 1);
      expect(q.t).toBeGreaterThanOrEqual(view.top * BH - 1); expect(q.b).toBeLessThanOrEqual(view.bottom * BH + 1);
    });
    for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) expect(overlap(rs[i], rs[j])).toBe(false);
    // Row order: left to right, then down.
    expect(r.points[1][0]).toBeGreaterThan(r.points[0][0]);
    expect(r.points[6][1]).toBeGreaterThan(r.points[0][1]);
    r.widths.forEach((w) => expect(w).toBeGreaterThan(PIECE_W_MIN));
  });
  it("a view wider than board plus margin keeps every centre within the margin", () => {
    const r = layoutPieceBatch(similar, { left: -3, top: -2, right: 4, bottom: 3 }, BW, BH);
    r.points.forEach(([x, y]) => {
      expect(x).toBeGreaterThanOrEqual(-MARKUP_MARGIN); expect(x).toBeLessThanOrEqual(1 + MARKUP_MARGIN);
      expect(y).toBeGreaterThanOrEqual(-MARKUP_MARGIN); expect(y).toBeLessThanOrEqual(1 + MARKUP_MARGIN);
    });
    const rs = rects(similar, r);
    for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) expect(overlap(rs[i], rs[j])).toBe(false);
  });
  it("empty batch", () => expect(layoutPieceBatch([], whole, BW, BH)).toEqual({ widths: [], points: [] }));
});
