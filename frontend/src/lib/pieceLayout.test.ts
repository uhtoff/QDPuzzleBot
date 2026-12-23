import { describe, expect, it } from "vitest";
import { MARKUP_MARGIN } from "./canvasMath";
import { PIECE_W, PIECE_W_MIN } from "./pieceEdit";
import { boardScale, layoutPieceBatch, sameWidthSizes } from "./pieceLayout";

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
  it("a NaN or zero-width view falls back to the board: every centre finite and near the board", () => {
    const two = [{ w: 400, h: 300 }, { w: 800, h: 600 }];
    const views = [
      { left: NaN, top: NaN, right: NaN, bottom: NaN },
      { left: 0.3, top: 0.2, right: 0.3, bottom: 0.8 },
    ];
    for (const v of views) {
      const r = layoutPieceBatch(two, v, BW, BH);
      r.widths.forEach((w) => expect(Number.isFinite(w)).toBe(true));
      r.points.flat().forEach((n) => { expect(Number.isFinite(n)).toBe(true); expect(n).toBeGreaterThanOrEqual(-0.25); expect(n).toBeLessThanOrEqual(1.25); });
    }
  });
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
  it("a tall narrow view: height is the binding limit, the grid stays inside it", () => {
    const tall = [{ w: 100, h: 800 }, { w: 100, h: 800 }, { w: 100, h: 800 }, { w: 100, h: 800 }];
    const view = { left: 0.4, top: 0, right: 0.6, bottom: 1 };
    const r = layoutPieceBatch(tall, view, BW, BH);
    rects(tall, r).forEach((q) => {
      expect(q.b).toBeLessThanOrEqual(view.bottom * BH + 1); expect(q.t).toBeGreaterThanOrEqual(view.top * BH - 1);
      expect(q.l).toBeGreaterThanOrEqual(view.left * BW - 1); expect(q.r).toBeLessThanOrEqual(view.right * BW + 1);
    });
  });
  it("a degenerate or inverted view falls back to the whole board", () => {
    const sizes = [{ w: 400, h: 300 }, { w: 800, h: 600 }, { w: 500, h: 500 }];
    const want = layoutPieceBatch(sizes, whole, BW, BH);
    for (const v of [
      { left: 0.5, top: 0.2, right: 0.51, bottom: 0.9 },
      { left: 0.2, top: 0.5, right: 0.9, bottom: 0.52 },
      { left: 0.8, top: 0.2, right: 0.3, bottom: 0.9 },
      { left: 3, top: 3, right: 4, bottom: 4 },
    ]) expect(layoutPieceBatch(sizes, v, BW, BH)).toEqual(want);
  });
  it("zero or negative sizes do not give NaN or Infinity", () => {
    const r = layoutPieceBatch([{ w: 0, h: 0 }, { w: -5, h: 10 }, { w: 400, h: 300 }], whole, BW, BH);
    [...r.widths, ...r.points.flat()].forEach((n) => expect(Number.isFinite(n)).toBe(true));
    const z = layoutPieceBatch([{ w: 0, h: 0 }, { w: -1, h: -1 }], whole, BW, BH);
    [...z.widths, ...z.points.flat()].forEach((n) => expect(Number.isFinite(n)).toBe(true));
  });
});

describe("boardScale and a batch at the board's scale", () => {
  const BWX = 1000;
  it("two pieces at scale 0.4 give a new 500 px picture w = 500 x 0.4 / boardW", () => {
    // w x boardW / naturalW = 0.4 for both.
    const k = boardScale([{ w: 0.2, naturalW: 500 }, { w: 0.4, naturalW: 1000 }], BWX);
    expect(k).toBeCloseTo(0.4, 10);
    const r = layoutPieceBatch([{ w: 500, h: 300 }], whole, BWX, 800, k);
    expect(r.widths).toEqual([Math.round((500 * 0.4 / BWX) * 10000) / 10000]);
  });
  it("the median ignores one outlier", () => {
    const k = boardScale([{ w: 0.2, naturalW: 500 }, { w: 0.2, naturalW: 500 }, { w: 1.5, naturalW: 100 }], BWX);
    expect(k).toBeCloseTo(0.4, 10);
  });
  it("pieces with an unknown source size are left out; none known gives null", () => {
    expect(boardScale([{ w: 0.2, naturalW: 500 }, { w: 0.9, naturalW: null }, { w: 0.9, naturalW: undefined }], BWX)).toBeCloseTo(0.4, 10);
    expect(boardScale([{ w: 0.2, naturalW: null }], BWX)).toBeNull();
    expect(boardScale([], BWX)).toBeNull();
  });
  it("no scale: the fit-to-view result is unchanged", () => {
    const sizes = [{ w: 400, h: 300 }, { w: 800, h: 600 }];
    const want = layoutPieceBatch(sizes, whole, BWX, 800);
    expect(layoutPieceBatch(sizes, whole, BWX, 800, null)).toEqual(want);
    expect(layoutPieceBatch(sizes, whole, BWX, 800, undefined)).toEqual(want);
  });
  it("a batch bigger than the view keeps the scale and starts in the view; centres stay in the margin", () => {
    const sizes = Array.from({ length: 9 }, () => ({ w: 2000, h: 1500 }));
    const view = { left: 0.1, top: 0.1, right: 0.3, bottom: 0.3 };
    const r = layoutPieceBatch(sizes, view, BWX, 800, 0.4);
    expect(new Set(r.widths).size).toBe(1);
    expect(r.widths[0]).toBe(0.8);
    expect(r.points[0][0]).toBeGreaterThanOrEqual(0.1);
    expect(new Set(r.points.map(([x, y]) => `${x},${y}`)).size).toBe(9); // none on top of another point
    for (const [x, y] of r.points) for (const v of [x, y]) { expect(v).toBeGreaterThanOrEqual(-0.25); expect(v).toBeLessThanOrEqual(1.25); }
  });
});

describe("sameWidthSizes", () => {
  it("gives every picture the widest width, height from its own aspect ratio, rounded", () => {
    expect(sameWidthSizes([{ w: 721, h: 420 }, { w: 903, h: 527 }, { w: 1284, h: 750 }]))
      .toEqual([{ w: 1284, h: 748 }, { w: 1284, h: 749 }, { w: 1284, h: 750 }]);
  });
  it("leaves an empty batch alone", () => expect(sameWidthSizes([])).toEqual([]));
});

describe("layoutPieceBatch on a grown board", () => {
  it("lays pieces out in a view that lies in the grown part, where the plain margin would pull them back", () => {
    // The view is the strip below the picture: y from 1.5 to 2.1. The board has grown 1.0 down.
    const view = { left: 0.2, right: 0.8, top: 1.5, bottom: 2.1 };
    const sizes = [{ w: 100, h: 100 }, { w: 100, h: 100 }];
    const grown = layoutPieceBatch(sizes, view, 1000, 1000, null, { x0: -0.25, x1: 1.25, y0: -0.25, y1: 2.25 });
    for (const [x, y] of grown.points) {
      expect(x).toBeGreaterThan(0.2); expect(x).toBeLessThan(0.8);
      expect(y).toBeGreaterThan(1.5); expect(y).toBeLessThan(2.1);
    }
    // Without the grown limits the same view is off the board plus margin, so the board is used.
    const plain = layoutPieceBatch(sizes, view, 1000, 1000, null);
    for (const [, y] of plain.points) expect(y).toBeLessThanOrEqual(1.25);
  });
});
