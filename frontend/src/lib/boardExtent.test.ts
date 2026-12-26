import { describe, expect, it } from "vitest";
import type { MediaMark } from "../types";
import { boardGrow, boardLimits, extentBox, fitZoom, holdMove, NO_GROW, normIn } from "./boardExtent";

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
  it("asks for nothing for ink inside the picture's own band, where it has always been allowed", () => {
    expect(boardGrow([pen], W, H)).toBe(NO_GROW); // reaches y = 1.2
    const corner = { id: 98, kind: "text", shape: { points: [[-0.25, 1.25]], size: 0.05 }, style: {} } as unknown as MediaMark;
    expect(boardGrow([corner], W, H)).toBe(NO_GROW);
  });
  it("keeps the board big enough that ink further out stays inside its band, side by side", () => {
    const far = { id: 97, kind: "pen", shape: { points: [[0.5, 0.5], [0.5, 2.2], [-0.6, 0.5]] }, style: {} } as unknown as MediaMark;
    // Down: 1.2 past the picture, less the 0.25 band. Left: 0.6 past, less the band.
    expect(boardGrow([far], W, H)).toEqual({ l: 0.35, t: 0, r: 0, b: 0.95 });
    const stamp = { id: 96, kind: "stamp", shape: { points: [[1.5, -0.4]], size: 0.05, symbol: "tick" }, style: {} } as unknown as MediaMark;
    expect(boardGrow([stamp], W, H)).toEqual({ l: 0, t: 0.15, r: 0.25, b: 0 });
  });
  it("takes the larger of what the pieces and the ink ask for on each side", () => {
    const far = { id: 97, kind: "pen", shape: { points: [[0.5, 0.5], [0.5, 2.2]] }, style: {} } as unknown as MediaMark;
    // The piece alone asks for 0.65 down (see above); the ink for 0.95.
    expect(boardGrow([piece(1, 0.5, 1.3), far], W, H).b).toBe(0.95);
    // A piece further down than the ink wins instead: bottom at 2.5 = 1.5 past, plus 0.25.
    expect(boardGrow([piece(1, 0.5, 2.4), far], W, H).b).toBe(1.75);
  });
  it("ink sitting in the band of a grown board does not make it grow further when the piece leaves", () => {
    // With the piece: b = 0.65, so the band reaches 1.9. Ink drawn at y = 1.85 is inside it.
    const ink = { id: 95, kind: "pen", shape: { points: [[0.4, 1.85], [0.6, 1.85]] }, style: {} } as unknown as MediaMark;
    expect(boardGrow([piece(1, 0.5, 1.3), ink], W, H).b).toBe(0.65);
    // Without the piece the board shrinks only as far as keeps that ink in its band: 0.85 - 0.25.
    expect(boardGrow([ink], W, H).b).toBe(0.6);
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

describe("normIn", () => {
  const rect = { left: 100, top: 50, width: 400, height: 200 };
  it("maps a client point to the picture, x by its width and y by its height", () => {
    expect(normIn(300, 100, rect, boardLimits())).toEqual([0.5, 0.25]);
  });
  it("holds the point inside the limits, each side its own", () => {
    const limits = { x0: -0.75, x1: 1.25, y0: -0.25, y1: 2.25 };
    expect(normIn(-5000, 5000, rect, limits)).toEqual([-0.75, 2.25]);
    expect(normIn(5000, -5000, rect, limits)).toEqual([1.25, -0.25]);
    expect(normIn(100, 450, rect, limits)).toEqual([0, 2]); // on the grown part: not pulled back
  });
  it("is null for a picture with no size", () => {
    expect(normIn(1, 1, { left: 0, top: 0, width: 0, height: 10 }, boardLimits())).toBeNull();
  });
});

describe("holdMove", () => {
  const limits = { x0: -0.25, x1: 1.25, y0: -0.25, y1: 2.25 };
  it("lets a move through that keeps every point inside", () => {
    expect(holdMove([[0.2, 0.3], [0.6, 0.9]], 0.1, 0.5, limits)).toEqual([0.1, 0.5]);
  });
  it("holds the delta at the first point to reach an edge, x and y each on their own", () => {
    const [dx, dy] = holdMove([[0.2, 0.3], [0.6, 0.9]], 5, 5, limits);
    expect(dx).toBeCloseTo(0.65); // 0.6 -> 1.25
    expect(dy).toBeCloseTo(1.35); // 0.9 -> 2.25
    const [lx, ly] = holdMove([[0.2, 0.3], [0.6, 0.9]], -5, -5, limits);
    expect(lx).toBeCloseTo(-0.45); // 0.2 -> -0.25
    expect(ly).toBeCloseTo(-0.55); // 0.3 -> -0.25
  });
  it("does not drag a point that is already outside back in, but lets it move inwards", () => {
    // A point at y = 3 (the board has since shrunk): it may not go further down, may come up.
    expect(holdMove([[0.5, 3]], 0, 1, limits)).toEqual([0, 0]);
    expect(holdMove([[0.5, 3]], 0, -1, limits)).toEqual([0, -1]);
  });
});
