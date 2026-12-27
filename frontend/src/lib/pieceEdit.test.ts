import { describe, expect, it } from "vitest";
import { MARKUP_MARGIN, type ViewTransform } from "./canvasMath";
import {
  PIECE_W_MAX, PIECE_W_MIN, dragPiece, pieceHandleAt, pieceHandleSpots, piecePatch, placePieceBar,
} from "./pieceEdit";
import type { MediaMark } from "../types";

const piece = (id: number, cx: number, cy: number, w: number, ar: number, rot: number, locked = false) =>
  ({ id, media_id: 1, kind: "piece", text: null, style: {},
     shape: { points: [[cx, cy]], media: 9, w, ar, rot, locked } }) as unknown as MediaMark;

const BW = 1000, BH = 500;
/** Board px drawn 2x on screen, offset by (100, 50). */
const VIEW: ViewTransform = { scale: 2, offset: { x: 100, y: 50 } };
const screen = (x: number, y: number) => ({ x: x * 2 + 100, y: y * 2 + 50 });

describe("pieceHandleAt", () => {
  // Piece centre (500, 250) board px, 200 wide, 100 tall, unrotated.
  const m = piece(1, 0.5, 0.5, 0.2, 0.5, 0);
  it("finds each corner, the rotate handle and the body", () => {
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(400, 200))).toBe("nw");
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(600, 200))).toBe("ne");
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(600, 300))).toBe("se");
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(400, 300))).toBe("sw");
    // 24 screen px above the top edge's midpoint.
    const top = screen(500, 200);
    expect(pieceHandleAt(m, BW, BH, VIEW, { x: top.x, y: top.y - 24 })).toBe("rotate");
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(520, 260))).toBe("body");
  });
  it("a side midpoint is the body, not a side handle (pieces keep their shape)", () => {
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(600, 250))).toBe("body");
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(500, 300))).toBe("body");
  });
  it("outside the piece is nothing", () => {
    expect(pieceHandleAt(m, BW, BH, VIEW, screen(700, 250))).toBeNull();
  });
});

describe("pieceHandleSpots", () => {
  it("corners and rotate in board px, the rotate handle a fixed screen distance out", () => {
    const m = piece(1, 0.5, 0.5, 0.2, 0.5, 0);
    const at1 = pieceHandleSpots(m, BW, BH, 1);
    expect(Object.keys(at1).sort()).toEqual(["ne", "nw", "rotate", "se", "sw"]);
    expect(at1.nw.x).toBeCloseTo(400);
    expect(at1.nw.y).toBeCloseTo(200);
    expect(at1.se.x).toBeCloseTo(600);
    expect(at1.se.y).toBeCloseTo(300);
    expect(at1.rotate.y).toBeCloseTo(200 - 24);
    // At zoom 4 the same 24 screen px is 6 board px.
    expect(pieceHandleSpots(m, BW, BH, 4).rotate.y).toBeCloseTo(200 - 6);
  });
});

describe("dragPiece", () => {
  const m = piece(1, 0.5, 0.5, 0.2, 0.5, 0);
  it("body moves the centre only", () => {
    const r = dragPiece(m, BW, BH, "body", { x: 500, y: 250 }, { x: 600, y: 300 }, false);
    expect(r.points[0][0]).toBeCloseTo(0.6);
    expect(r.points[0][1]).toBeCloseTo(0.6);
    expect(r.w).toBeCloseTo(0.2);
    expect(r.rot).toBe(0);
  });
  it("body keeps the centre inside the margin", () => {
    const r = dragPiece(m, BW, BH, "body", { x: 500, y: 250 }, { x: 5000, y: -5000 }, false);
    expect(r.points[0]).toEqual([1 + MARKUP_MARGIN, -MARKUP_MARGIN]);
  });
  it("on a grown board the body may go as far as the board's own limits, each side its own", () => {
    // Grown 1.0 down and 0.5 left only.
    const limits = { x0: -0.75, x1: 1.25, y0: -0.25, y1: 2.25 };
    const far = dragPiece(m, BW, BH, "body", { x: 500, y: 250 }, { x: -5000, y: 5000 }, false, limits);
    expect(far.points).toEqual([[-0.75, 2.25]]);
    const other = dragPiece(m, BW, BH, "body", { x: 500, y: 250 }, { x: 5000, y: -5000 }, false, limits);
    expect(other.points).toEqual([[1.25, -0.25]]);
  });
  it("a corner scales the width about the centre, keeping the centre", () => {
    // Dragging the se corner from (600,300) to (700,350) doubles the distance from the centre.
    const r = dragPiece(m, BW, BH, "se", { x: 600, y: 300 }, { x: 700, y: 350 }, false);
    expect(r.w).toBeCloseTo(0.4);
    expect(r.points[0]).toEqual([0.5, 0.5]);
  });
  it("a corner never takes the width outside what the server accepts", () => {
    const tiny = dragPiece(m, BW, BH, "se", { x: 600, y: 300 }, { x: 500.01, y: 250 }, false).w;
    expect(tiny).toBeGreaterThanOrEqual(PIECE_W_MIN);
    expect(tiny).toBeLessThan(0.02);
    expect(dragPiece(m, BW, BH, "nw", { x: 400, y: 200 }, { x: -100000, y: -50000 }, false).w).toBe(PIECE_W_MAX);
  });
  it("rotate turns by the angle swept about the centre; Shift snaps to 15 degrees", () => {
    // From straight right of the centre to straight below it: +90 (clockwise on screen).
    expect(dragPiece(m, BW, BH, "rotate", { x: 600, y: 250 }, { x: 500, y: 350 }, false).rot).toBeCloseTo(90);
    const free = dragPiece(m, BW, BH, "rotate", { x: 600, y: 250 }, { x: 600, y: 270 }, false).rot;
    expect(free).toBeCloseTo((Math.atan2(20, 100) * 180) / Math.PI);
    expect(dragPiece(m, BW, BH, "rotate", { x: 600, y: 250 }, { x: 600, y: 270 }, true).rot).toBe(15);
  });
  it("rotation stays in (-180, 180]", () => {
    const turned = piece(1, 0.5, 0.5, 0.2, 0.5, 170);
    expect(dragPiece(turned, BW, BH, "rotate", { x: 600, y: 250 }, { x: 500, y: 350 }, false).rot).toBeCloseTo(-100);
  });
});

describe("piecePatch", () => {
  const m = piece(1, 0.5, 0.5, 0.2, 0.5, 10);
  it("a move sends points only, a resize piece.w only, a rotation piece.rot only", () => {
    expect(piecePatch(m, "body", { points: [[0.61234, 0.4]], w: 0.2, rot: 10 }))
      .toEqual({ points: [[0.6123, 0.4]] });
    expect(piecePatch(m, "ne", { points: [[0.5, 0.5]], w: 0.31234, rot: 10 })).toEqual({ piece: { w: 0.3123 } });
    expect(piecePatch(m, "rotate", { points: [[0.5, 0.5]], w: 0.2, rot: 45.123 })).toEqual({ piece: { rot: 45.12 } });
  });
  it("nothing changed is no patch", () => {
    expect(piecePatch(m, "body", { points: [[0.5, 0.5]], w: 0.2, rot: 10 })).toBeNull();
    expect(piecePatch(m, "sw", { points: [[0.5, 0.5]], w: 0.2, rot: 10 })).toBeNull();
    expect(piecePatch(m, "rotate", { points: [[0.5, 0.5]], w: 0.2, rot: 10 })).toBeNull();
  });
});

describe("placePieceBar", () => {
  const frame = { w: 800, h: 600 }, bar = { w: 200, h: 40 };
  it("goes below the piece when there is room", () => {
    expect(placePieceBar({ x: 300, y: 100, w: 100, h: 100 }, frame, bar))
      .toEqual({ left: 250, top: 210, placement: "below" });
  });
  it("goes above when there is no room below but room above", () => {
    expect(placePieceBar({ x: 300, y: 400, w: 100, h: 180 }, frame, bar))
      .toEqual({ left: 250, top: 350, placement: "above" });
  });
  it("is pinned inside the bottom edge when neither fits", () => {
    expect(placePieceBar({ x: 300, y: 20, w: 100, h: 570 }, frame, bar))
      .toEqual({ left: 250, top: 560, placement: "pinned" });
  });
  it("is clamped inside the frame at the left and right edges", () => {
    expect(placePieceBar({ x: 0, y: 100, w: 50, h: 50 }, frame, bar).left).toBe(0);
    expect(placePieceBar({ x: 760, y: 100, w: 40, h: 50 }, frame, bar).left).toBe(600);
  });
  // The rotate handle stands off the piece's own top edge, wherever that edge has been turned to.
  it("goes below a rotate handle that points down (a piece turned upside down)", () => {
    expect(placePieceBar({ x: 300, y: 100, w: 100, h: 100 }, frame, bar, { x: 350, y: 224 }))
      .toEqual({ left: 250, top: 239, placement: "below" });
  });
  it("goes above a rotate handle that points up, when the bar is above", () => {
    expect(placePieceBar({ x: 300, y: 400, w: 100, h: 180 }, frame, bar, { x: 350, y: 376 }))
      .toEqual({ left: 250, top: 321, placement: "above" });
  });
  it("a handle on the far side, or out to the side, does not move the bar", () => {
    const box = { x: 300, y: 100, w: 100, h: 100 };
    expect(placePieceBar(box, frame, bar, { x: 350, y: 76 })).toEqual(placePieceBar(box, frame, bar));
    expect(placePieceBar(box, frame, bar, { x: 424, y: 150 })).toEqual(placePieceBar(box, frame, bar));
  });
  it("is pinned to the top edge when the handle is where the bottom one would put it", () => {
    expect(placePieceBar({ x: 300, y: 20, w: 100, h: 530 }, frame, bar, { x: 350, y: 574 }))
      .toEqual({ left: 250, top: 0, placement: "pinned" });
    // Clear of the bar to one side, the bottom edge is still the place.
    expect(placePieceBar({ x: 300, y: 20, w: 100, h: 570 }, frame, bar, { x: 500, y: 574 }).top).toBe(560);
  });
});
