import { describe, expect, it } from "vitest";
import type { MediaMark } from "../types";
import { boxBetween, groupBounds, groupLock, groupMove, piecesInBox, toggleSelected } from "./pieceSelect";

// Board 1000x500. A piece of w 0.1 is 100 px wide; ar is height / width.
const piece = (id: number, x: number, y: number, o: { w?: number; ar?: number; rot?: number; locked?: boolean; z?: number } = {}): MediaMark =>
  ({ id, kind: "piece", shape: { points: [[x, y]], media: id, w: o.w ?? 0.1, ar: o.ar ?? 1, rot: o.rot ?? 0, locked: o.locked ?? false, z: o.z }, style: {} }) as unknown as MediaMark;
const W = 1000, H = 500;

describe("toggleSelected", () => {
  it("adds a new id at the end and takes an existing one out", () => {
    expect(toggleSelected([3, 1], 2)).toEqual([3, 1, 2]);
    expect(toggleSelected([3, 1, 2], 1)).toEqual([3, 2]);
  });
});

describe("boxBetween", () => {
  it("is the same box whichever corner the drag started from", () => {
    expect(boxBetween({ x: 300, y: 50 }, { x: 100, y: 250 })).toEqual({ x: 100, y: 50, w: 200, h: 200 });
    expect(boxBetween({ x: 100, y: 250 }, { x: 300, y: 50 })).toEqual({ x: 100, y: 50, w: 200, h: 200 });
  });
});

describe("piecesInBox", () => {
  // a: 50..150 x 50..150.  b: 450..550 x 200..300.  c: 850..950 x 350..450.
  const a = piece(1, 0.1, 0.2), b = piece(2, 0.5, 0.5), c = piece(3, 0.9, 0.8);
  it("takes the pieces the box touches and leaves the rest", () => {
    expect(piecesInBox([a, b, c], W, H, { x: 140, y: 140, w: 320, h: 70 })).toEqual([1, 2]);
    expect(piecesInBox([a, b, c], W, H, { x: 160, y: 0, w: 280, h: 500 })).toEqual([]);
  });
  it("counts a piece the box only clips at a corner", () => {
    expect(piecesInBox([a, b, c], W, H, { x: 945, y: 445, w: 40, h: 40 })).toEqual([3]);
  });
  it("uses x for width and y for height (a wide, flat piece)", () => {
    // 400 px wide, 40 px tall, centred (500, 250): 300..700 x 230..270.
    const flat = piece(4, 0.5, 0.5, { w: 0.4, ar: 0.1 });
    expect(piecesInBox([flat], W, H, { x: 310, y: 280, w: 10, h: 10 })).toEqual([]); // beside it in y
    expect(piecesInBox([flat], W, H, { x: 310, y: 260, w: 10, h: 5 })).toEqual([4]);
    expect(piecesInBox([flat], W, H, { x: 480, y: 100, w: 10, h: 100 })).toEqual([]); // above it
  });
  it("counts a turned piece by the upright box around it", () => {
    // The flat piece turned 90deg stands 40 wide and 400 tall: 480..520 x 50..450.
    const stood = piece(4, 0.5, 0.5, { w: 0.4, ar: 0.1, rot: 90 });
    expect(piecesInBox([stood], W, H, { x: 490, y: 60, w: 10, h: 10 })).toEqual([4]);
    expect(piecesInBox([stood], W, H, { x: 310, y: 245, w: 10, h: 10 })).toEqual([]);
  });
  it("lists them bottom of the stack first, and ignores ink", () => {
    const ink = { id: 9, kind: "pen", shape: { points: [[0.1, 0.2]] }, style: {} } as unknown as MediaMark;
    expect(piecesInBox([piece(1, 0.1, 0.2, { z: 5 }), ink, piece(2, 0.12, 0.2, { z: 1 })], W, H, { x: 0, y: 0, w: 1000, h: 500 }))
      .toEqual([2, 1]);
  });
});

describe("groupBounds", () => {
  it("is the box around all of them", () => {
    expect(groupBounds([piece(1, 0.1, 0.2), piece(2, 0.5, 0.5)], W, H)).toEqual({ x: 50, y: 50, w: 500, h: 250 });
    expect(groupBounds([], W, H)).toBeNull();
  });
});

describe("groupMove", () => {
  const a = piece(1, 0.2, 0.3), b = piece(2, 0.6, 0.9, { w: 0.3, rot: 45 });
  it("moves every piece by the same delta and keeps each one's width and turn", () => {
    const g = groupMove([a, b], 0.1, -0.2);
    expect(g.get(1)!.points[0][0]).toBeCloseTo(0.3);
    expect(g.get(1)!.points[0][1]).toBeCloseTo(0.1);
    expect(g.get(2)!.points[0][0]).toBeCloseTo(0.7);
    expect(g.get(2)!.points[0][1]).toBeCloseTo(0.7);
    expect(g.get(2)).toMatchObject({ w: 0.3, rot: 45 });
    expect(g.get(1)).toMatchObject({ w: 0.1, rot: 0 });
  });
  it("stops the whole group when one piece reaches the margin, keeping the layout", () => {
    // b's y is 0.9; the margin lets a centre reach 1.25, so the group can go down 0.35 at most.
    const g = groupMove([a, b], 0, 1);
    expect(g.get(2)!.points[0][1]).toBeCloseTo(1.25);
    expect(g.get(1)!.points[0][1]).toBeCloseTo(0.65);
    // And left: a's x is 0.2, so 0.45 at most.
    const l = groupMove([a, b], -1, 0);
    expect(l.get(1)!.points[0][0]).toBeCloseTo(-0.25);
    expect(l.get(2)!.points[0][0]).toBeCloseTo(0.15);
  });
});

describe("groupLock", () => {
  it("locks only the pieces still unlocked when any is", () => {
    expect(groupLock([piece(1, 0, 0, { locked: true }), piece(2, 0, 0), piece(3, 0, 0)])).toEqual({ locked: true, ids: [2, 3] });
  });
  it("unlocks all when every piece is locked", () => {
    expect(groupLock([piece(1, 0, 0, { locked: true }), piece(2, 0, 0, { locked: true })])).toEqual({ locked: false, ids: [1, 2] });
  });
  it("is nothing for no pieces", () => {
    expect(groupLock([])).toBeNull();
  });
});

describe("groupMove on a grown board", () => {
  it("lets the group travel to the grown board's limits, and holds it there together", () => {
    const a = piece(1, 0.2, 0.3), b = piece(2, 0.6, 0.9);
    // The board has grown 1.0 downwards and 0.5 to the left: limits y1 = 2.25, x0 = -0.75.
    const limits = { x0: -0.75, x1: 1.25, y0: -0.25, y1: 2.25 };
    const down = groupMove([a, b], 0, 5, limits);
    expect(down.get(2)!.points[0][1]).toBeCloseTo(2.25);
    expect(down.get(1)!.points[0][1]).toBeCloseTo(1.65);
    const left = groupMove([a, b], -5, 0, limits);
    expect(left.get(1)!.points[0][0]).toBeCloseTo(-0.75);
    expect(left.get(2)!.points[0][0]).toBeCloseTo(-0.35);
    // The sides that have not grown keep the picture's own margin.
    const up = groupMove([a, b], 0, -5, limits);
    expect(up.get(1)!.points[0][1]).toBeCloseTo(-0.25);
  });
});
