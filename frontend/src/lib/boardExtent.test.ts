import { describe, expect, it } from "vitest";
import type { MediaMark } from "../types";
import { boardGrow, extentBox, fitZoom, NO_GROW, boardLimits } from "./boardExtent";

// Board 1000 x 500. A piece of w 0.2 is 200 px wide; ar is height / width.
const W = 1000, H = 500;
const piece = (id: number, x: number, y: number, o: { w?: number; ar?: number; rot?: number } = {}): MediaMark =>
  ({ id, kind: "piece", shape: { points: [[x, y]], media: id, w: o.w ?? 0.2, ar: o.ar ?? 0.5, rot: o.rot ?? 0, locked: false }, style: {} }) as unknown as MediaMark;
const pen = { id: 99, kind: "pen", shape: { points: [[0.5, 0.5], [0.5, 1.2]] }, style: {} } as unknown as MediaMark;

describe("boardGrow", () => {
  it("is nothing while every piece is inside the picture, edge to edge", () => {
    // 200 x 100 px, centred (100, 50): exactly in the top-left corner.
    expect(boardGrow([piece(1, 0.1, 0.1), piece(2, 0.9, 0.9)], W, H)).toBe(NO_GROW);
    expect(boardGrow([], W, H)).toBe(NO_GROW);
  });
  it("grows the side a piece passes, by how far it reaches plus a quarter board of spare room", () => {
    // Centred at y = 1.3: 650 px down, 100 px tall, so its bottom is at 700 = 200 px (0.4) past.
    expect(boardGrow([piece(1, 0.5, 1.3)], W, H)).toEqual({ l: 0, t: 0, r: 0, b: 0.65 });
    // Centred at x = -0.05: 100 px left of... its left edge is at -150 px = 0.15 past.
    expect(boardGrow([piece(1, -0.05, 0.5)], W, H)).toEqual({ l: 0.4, t: 0, r: 0, b: 0 });
  });
  it("keeps x with the width and y with the height, each side from its own furthest piece", () => {
    const g = boardGrow([piece(1, 1.2, 0.5), piece(2, 0.5, -0.5), piece(3, 1.05, 0.5), piece(4, 0.5, -0.2)], W, H);
    // Right: piece 1's right edge at 1300 px = 0.3 past. Top: piece 2's top at -300 px = 0.6 of 500 past.
    expect(g).toEqual({ l: 0, t: 0.85, r: 0.55, b: 0 });
  });
  it("counts a turned piece by where its corners reach", () => {
    // 200 x 100 turned 90deg stands 100 wide, 200 tall. Centred at y = 0.9 (450 px): bottom at 550 = 0.1 past.
    expect(boardGrow([piece(1, 0.5, 0.9, { rot: 90 })], W, H)).toEqual({ l: 0, t: 0, r: 0, b: 0.35 });
    // Unturned at the same centre it ends at 500: no growth.
    expect(boardGrow([piece(1, 0.5, 0.9)], W, H)).toBe(NO_GROW);
  });
  it("shrinks back when the piece comes back in", () => {
    expect(boardGrow([piece(1, 0.5, 1.3)], W, H).b).toBeGreaterThan(0);
    expect(boardGrow([piece(1, 0.5, 0.5)], W, H)).toBe(NO_GROW);
  });
  it("ignores ink in the margin", () => {
    expect(boardGrow([pen], W, H)).toBe(NO_GROW);
  });
  it("stops where the board plus its margin would pass what the server accepts", () => {
    expect(boardGrow([piece(1, 0.5, 5)], W, H).b).toBe(3.75);
  });
});

describe("boardLimits", () => {
  it("is the picture's own margin for a board that has not grown", () => {
    expect(boardLimits()).toEqual({ x0: -0.25, x1: 1.25, y0: -0.25, y1: 1.25 });
  });
  it("reaches a margin beyond each grown side, and no further on the others", () => {
    expect(boardLimits({ l: 0.4, t: 0, r: 0, b: 0.65 })).toEqual({ x0: -0.65, x1: 1.25, y0: -0.25, y1: 1.9 });
  });
  it("never passes what the server accepts", () => {
    const lim = boardLimits(boardGrow([piece(1, -4, 5), piece(2, 5, -4)], W, H));
    expect(lim).toEqual({ x0: -4, x1: 5, y0: -4, y1: 5 });
  });
});

describe("extentBox and fitZoom", () => {
  it("is the picture plus its margin when nothing has grown", () => {
    expect(extentBox(NO_GROW, 400, 200)).toEqual({ x: -100, y: -50, w: 600, h: 300 });
    expect(fitZoom(NO_GROW, 400, 200, 600, 300)).toBe(1);
    // Never more than 1, even for a small picture in a big frame.
    expect(fitZoom(NO_GROW, 40, 20, 600, 300)).toBe(1);
  });
  it("reaches further on the grown sides only", () => {
    expect(extentBox({ l: 0, t: 0.5, r: 0, b: 1 }, 400, 200)).toEqual({ x: -100, y: -150, w: 600, h: 600 });
  });
  it("zooms out to fit the taller of the two ways", () => {
    // Grown to 600 x 600 in a 600 x 300 frame: half.
    expect(fitZoom({ l: 0, t: 0.5, r: 0, b: 1 }, 400, 200, 600, 300)).toBe(0.5);
    // Grown sideways to 1200 x 300: also half, from the width.
    expect(fitZoom({ l: 0.5, t: 0, r: 1, b: 0 }, 400, 200, 600, 300)).toBe(0.5);
  });
});
