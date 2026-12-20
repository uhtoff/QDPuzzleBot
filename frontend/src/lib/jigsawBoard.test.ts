import { describe, expect, it } from "vitest";
import { boardLayout } from "./jigsawBoard";

type Placed = { cx: number; cy: number; w: number };
/** A placed piece's box in board px, given its natural aspect (h / w). */
const box = (p: Placed, ar: number, bw: number, bh: number) => {
  const w = p.w * bw, h = w * ar;
  return { l: p.cx * bw - w / 2, r: p.cx * bw + w / 2, t: p.cy * bh - h / 2, b: p.cy * bh + h / 2 };
};

describe("boardLayout", () => {
  it("is the minimum board, with nothing placed, when no pieces are given", () => {
    expect(boardLayout([])).toEqual({ boardW: 2000, boardH: 1500, placed: [] });
  });

  it("puts two pieces inside the board, apart, left to right in the order given", () => {
    const { boardW, boardH, placed } = boardLayout([{ w: 800, h: 600 }, { w: 800, h: 600 }]);
    expect(placed).toHaveLength(2);
    const [a, b] = placed.map((p) => box(p, 0.75, boardW, boardH));
    for (const r of [a, b]) {
      expect(r.l).toBeGreaterThanOrEqual(0);
      expect(r.t).toBeGreaterThanOrEqual(0);
      expect(r.r).toBeLessThanOrEqual(boardW);
      expect(r.b).toBeLessThanOrEqual(boardH);
    }
    expect(a.r).toBeLessThan(b.l); // not overlapping, order kept
    expect(placed[0].cx).toBeLessThan(placed[1].cx);
    expect(placed[0].cx).not.toBe(placed[1].cx);
  });

  it("keeps the natural size when the board is not capped", () => {
    const { boardW, placed } = boardLayout([{ w: 800, h: 600 }]);
    expect(placed[0].w * boardW).toBeCloseTo(800, 5);
  });

  it("scales a very large piece down so the board's longest side is at most 4096", () => {
    const { boardW, boardH, placed } = boardLayout([{ w: 6000, h: 4000 }]);
    expect(Math.max(boardW, boardH)).toBeLessThanOrEqual(4096);
    const r = box(placed[0], 4000 / 6000, boardW, boardH);
    expect(r.l).toBeGreaterThanOrEqual(0);
    expect(r.t).toBeGreaterThanOrEqual(0);
    expect(r.r).toBeLessThanOrEqual(boardW);
    expect(r.b).toBeLessThanOrEqual(boardH);
  });

  it("lays four pieces out in a 2 by 2 grid in row order without overlap", () => {
    const sizes = [{ w: 500, h: 400 }, { w: 300, h: 700 }, { w: 600, h: 300 }, { w: 400, h: 400 }];
    const { boardW, boardH, placed } = boardLayout(sizes);
    const boxes = placed.map((p, i) => box(p, sizes[i].h / sizes[i].w, boardW, boardH));
    for (let i = 0; i < 4; i++) for (let j = i + 1; j < 4; j++) {
      const a = boxes[i], b = boxes[j];
      const apart = a.r <= b.l || b.r <= a.l || a.b <= b.t || b.b <= a.t;
      expect(apart).toBe(true);
    }
    expect(placed[1].cx).toBeGreaterThan(placed[0].cx);
    expect(placed[2].cy).toBeGreaterThan(placed[0].cy);
    expect(placed[2].cx).toBeLessThan(placed[3].cx);
  });

  it("keeps a tiny piece beside a big one at a width the server accepts, inside the board", () => {
    const sizes = [{ w: 4000, h: 3000 }, { w: 15, h: 15 }];
    const { boardW, boardH, placed } = boardLayout(sizes);
    expect(placed[1].w).toBeGreaterThanOrEqual(0.005);
    expect(placed[1].w).toBeLessThanOrEqual(2);
    const r = box(placed[1], 1, boardW, boardH);
    expect(r.l).toBeGreaterThanOrEqual(0);
    expect(r.r).toBeLessThanOrEqual(boardW);
    expect(r.t).toBeGreaterThanOrEqual(0);
    expect(r.b).toBeLessThanOrEqual(boardH);
  });

  it("lays five mixed sizes out without overlap, in row order", () => {
    const sizes = [{ w: 900, h: 300 }, { w: 120, h: 800 }, { w: 15, h: 15 }, { w: 700, h: 700 }, { w: 300, h: 200 }];
    const { boardW, boardH, placed } = boardLayout(sizes);
    const boxes = placed.map((p, i) => box(p, sizes[i].h / sizes[i].w, boardW, boardH));
    for (let i = 0; i < 5; i++) for (let j = i + 1; j < 5; j++) {
      const a = boxes[i], b = boxes[j];
      expect(a.r <= b.l || b.r <= a.l || a.b <= b.t || b.b <= a.t).toBe(true);
    }
    // 3 columns: pieces 0-2 on the first row, left to right; 3-4 on the second.
    expect(placed[0].cx).toBeLessThan(placed[1].cx);
    expect(placed[1].cx).toBeLessThan(placed[2].cx);
    expect(placed[3].cy).toBeGreaterThan(placed[0].cy);
    expect(placed[3].cx).toBeLessThan(placed[4].cx);
  });
});
