import { describe, expect, it } from "vitest";
import { dragLayer } from "./overlay/geometry";
import { layerToPiece, marksOver, pieceHit, pieceToLayer, piecesUnder } from "./pieces";
import { clampMove, markHit, topMarkAt, translatePoints } from "./canvasMath";
import type { MediaMark } from "../types";

const piece = (id: number, cx: number, cy: number, w: number, ar: number, rot: number, locked = false) =>
  ({ id, media_id: 1, kind: "piece", text: null, style: {},
     shape: { points: [[cx, cy]], media: 9, w, ar, rot, locked } }) as unknown as MediaMark;
const pen = (id: number, points: [number, number][]) =>
  ({ id, media_id: 1, kind: "pen", text: null, style: { colour: "#000", width: 0.003, opacity: 1, arrow: false },
     shape: { points } }) as unknown as MediaMark;

const BW = 1000, BH = 500;

describe("pieceToLayer / layerToPiece", () => {
  it("maps to board px with a 1000-wide source", () => {
    const l = pieceToLayer(piece(1, 0.5, 0.25, 0.2, 0.5, 30), BW, BH);
    expect(l).toMatchObject({ cx: 500, cy: 125, srcW: 1000, srcH: 500, sx: 0.2, sy: 0.2, rot: 30,
      opacity: 1, blend: "normal", visible: true });
    expect(l.crop).toEqual({ x: 0, y: 0, w: 1000, h: 500 });
  });
  it("round-trips two different pieces", () => {
    for (const m of [piece(1, 0.3, 0.7, 0.15, 0.8, 45), piece(2, 0.9, 0.1, 0.4, 1.5, -20)]) {
      const r = layerToPiece(pieceToLayer(m, BW, BH), BW, BH);
      expect(r.points[0][0]).toBeCloseTo(m.shape.points[0][0]);
      expect(r.points[0][1]).toBeCloseTo(m.shape.points[0][1]);
      expect(r.w).toBeCloseTo(m.shape.w!);
      expect(r.rot).toBeCloseTo(m.shape.rot!);
    }
  });
  it("a corner drag changes w and leaves ar alone", () => {
    const m = piece(1, 0.5, 0.5, 0.2, 0.5, 0);
    const l = pieceToLayer(m, BW, BH);
    const d = dragLayer(l, "se", { x: 600, y: 300 }, { x: 800, y: 400 }, { shift: false });
    const r = layerToPiece(d, BW, BH);
    expect(r.w).toBeGreaterThan(0.2);
    expect(r.w).not.toBeCloseTo(0.2);
    expect(m.shape.ar).toBe(0.5);
    expect(d.srcH / d.srcW).toBeCloseTo(0.5);
  });
});

describe("pieceHit", () => {
  // 0.2 wide of 1000 = 200px, ar 0.5 -> 100px tall, centred (500,250), rotated 45deg.
  const m = piece(1, 0.5, 0.5, 0.2, 0.5, 45);
  it("hits the centre, misses the unrotated corner", () => {
    expect(pieceHit(m, BW, BH, 500, 250)).toBe(true);
    expect(pieceHit(m, BW, BH, 600, 300)).toBe(false); // unrotated corner
  });
  it("hits along the rotated long axis", () => {
    // 45deg clockwise: long axis runs toward +x,+y; 80px along it is inside.
    expect(pieceHit(m, BW, BH, 500 + 56, 250 + 56)).toBe(true);
    expect(pieceHit(m, BW, BH, 500 + 56, 250 - 56)).toBe(false);
  });
});

describe("marksOver / piecesUnder", () => {
  it("splits keeping stored order", () => {
    const a = pen(1, [[0, 0]]), p1 = piece(2, 0.5, 0.5, 0.1, 1, 0), b = pen(3, [[0, 0]]), p2 = piece(4, 0.5, 0.5, 0.1, 1, 0);
    const all = [a, p1, b, p2];
    expect(piecesUnder(all).map((x) => x.id)).toEqual([2, 4]);
    expect(marksOver(all).map((x) => x.id)).toEqual([1, 3]);
  });
});

describe("markHit / topMarkAt with pieces", () => {
  const p = piece(1, 0.5, 0.5, 0.2, 0.5, 0);
  it("markHit is false for a piece (eraser skips it)", () => {
    expect(markHit(p, BW, BH, 500, 250, 8)).toBe(false);
  });
  it("a stroke over a piece wins; bare piece is returned; locked too", () => {
    const s = pen(2, [[0.4, 0.5], [0.6, 0.5]]);
    expect(topMarkAt([p, s], BW, BH, 500, 250, 8)?.id).toBe(2);
    expect(topMarkAt([s, p], BW, BH, 500, 250, 8)?.id).toBe(2); // stroke wins whatever the order
    expect(topMarkAt([p], BW, BH, 500, 250, 8)?.id).toBe(1);
    const locked = piece(3, 0.5, 0.5, 0.2, 0.5, 0, true);
    expect(topMarkAt([locked], BW, BH, 500, 250, 8)?.id).toBe(3);
  });
  it("the topmost of overlapping pieces wins", () => {
    const a = piece(1, 0.5, 0.5, 0.2, 0.5, 0), b = piece(2, 0.5, 0.5, 0.2, 0.5, 0);
    expect(topMarkAt([a, b], BW, BH, 500, 250, 8)?.id).toBe(2);
    expect(topMarkAt([b, a], BW, BH, 500, 250, 8)?.id).toBe(1);
  });
  it("Move's clampMove/translatePoints cope with a piece's single point", () => {
    const pts = p.shape.points;
    const [dx, dy] = clampMove(pts, 5, -5, 0.25);
    expect(dx).toBeCloseTo(0.75);
    expect(dy).toBeCloseTo(-0.75);
    expect(translatePoints(pts, dx, dy)[0]).toEqual([1.25, -0.25]);
  });
});
