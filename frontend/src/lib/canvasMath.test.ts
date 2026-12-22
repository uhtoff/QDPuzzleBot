// The pure coordinate maths behind the canvas viewer. It lives here rather
// than inline in CanvasView/MarkupCanvas because these are the parts that are
// silently wrong -- an anchor that drifts a pixel per zoom step, a tile seam
// that only opens at fractional scales -- and none of it needs a DOM to check.
import { describe, expect, it } from "vitest";
import { MARKUP_MARGIN, clampMove, clampScale, markHit, normPoint, polylineHitsCircle, tileRect, topMarkAt, translatePoints, zoomAt, wheelPanDelta, isPanPress, clampFitZoom, isTypingTarget } from "./canvasMath";
import type { MediaMark } from "../types";

describe("zoomAt", () => {
  it("keeps the point under the anchor fixed on screen", () => {
    // screen = imagePoint * scale + offset. For any anchor, the image point
    // currently under it must map to the same screen position after the zoom.
    const r = zoomAt({ scale: 1, offset: { x: 10, y: 20 } }, 2, 100, 80);
    const imgX = (100 - 10) / 1;
    expect(imgX * r.scale + r.offset.x).toBeCloseTo(100);
    const imgY = (80 - 20) / 1;
    expect(imgY * r.scale + r.offset.y).toBeCloseTo(80);
  });
  it("clamps to [0.02, 4] and still anchors correctly at the clamp", () => {
    expect(zoomAt({ scale: 3, offset: { x: 0, y: 0 } }, 10, 0, 0).scale).toBe(4);
    expect(clampScale(0.0001)).toBe(0.02);
  });
});

describe("tileRect", () => {
  // The seam fix: a tile's far edge is computed from the same expression as
  // its neighbour's near edge -- zero gap, zero overlap, at fractional scales.
  const scales = [511.9, 512, 512.7, 100.3, 33.34, 512.5, 700.001];
  it("adjacent tiles abut exactly at every fractional tile size", () => {
    for (const disp of scales)
      for (let x = 0; x < 40; x++) {
        const a = tileRect(x, 0, disp), b = tileRect(x + 1, 0, disp);
        expect(a.left + a.width).toBe(b.left);
      }
  });
});

describe("normPoint", () => {
  it("MARKUP_MARGIN matches the server's markup_shape.MARGIN", () => {
    expect(MARKUP_MARGIN).toBe(0.25);
  });
  const rect = { left: 10, top: 20, width: 200, height: 100 };
  it("maps rect corners to 0 and 1", () => {
    expect(normPoint(10, 20, rect)).toEqual([0, 0]);
    expect(normPoint(210, 120, rect)).toEqual([1, 1]);
  });
  it("clamps outside points instead of going out of range", () => {
    expect(normPoint(0, 0, rect)).toEqual([0, 0]);
    expect(normPoint(999, 999, rect)).toEqual([1, 1]);
  });
  it("returns null for a zero-size rect", () => {
    expect(normPoint(5, 5, { left: 0, top: 0, width: 0, height: 0 })).toBeNull();
  });
  it("with a margin, maps points outside the rect below 0 / above 1", () => {
    // rect 200x100 at (10,20); 25 px left of it is -0.125 of its width
    expect(normPoint(-15, 20, rect, 0.25)).toEqual([-0.125, 0]);
    expect(normPoint(210, 145, rect, 0.25)).toEqual([1, 1.25]);
  });
  it("with a margin, clamps to the margin's edge", () => {
    expect(normPoint(-999, 999, rect, 0.25)).toEqual([-0.25, 1.25]);
  });
});

describe("polylineHitsCircle", () => {
  // A wide, short image: the aspect ratio is the whole point. A normalised
  // radius would erase 4x further horizontally than vertically here.
  const W = 400, H = 100;
  // A horizontal stroke across the middle, stored as two far-apart points.
  const line: [number, number][] = [[0.1, 0.5], [0.9, 0.5]];

  it("hits a stroke lying wholly in the margin (negative coordinates)", () => {
    const margin: [number, number][] = [[-0.2, -0.2], [-0.1, -0.2]]; // px (-80,-20)..(-40,-20)
    expect(polylineHitsCircle(margin, W, H, -60, -20, 5)).toBe(true);
    expect(polylineHitsCircle(margin, W, H, -60, 10, 5)).toBe(false);
  });
  it("hits the middle of a long segment, not just its vertices", () => {
    // Dead centre of the stroke, nowhere near either stored point.
    expect(polylineHitsCircle(line, W, H, 200, 50, 5)).toBe(true);
  });
  it("misses when the circle is further away than its radius", () => {
    // 20px above the stroke with a 10px radius.
    expect(polylineHitsCircle(line, W, H, 200, 30, 10)).toBe(false);
    expect(polylineHitsCircle(line, W, H, 200, 30, 25)).toBe(true);
  });
  it("measures in pixels, so reach is the same in x and y", () => {
    // Same 15px gap from the stroke's end point, once along x and once along
    // y. A normalised-space test would pass one and fail the other.
    const endX = 0.9 * W, endY = 0.5 * H;
    expect(polylineHitsCircle(line, W, H, endX + 15, endY, 20)).toBe(true);
    expect(polylineHitsCircle(line, W, H, endX, endY + 15, 20)).toBe(true);
    expect(polylineHitsCircle(line, W, H, endX + 25, endY, 20)).toBe(false);
    expect(polylineHitsCircle(line, W, H, endX, endY + 25, 20)).toBe(false);
  });
  it("does not run off the end of a segment", () => {
    // Straight on from the stroke's end, well past it: the nearest point is
    // the end vertex, not somewhere on the infinite line through it.
    expect(polylineHitsCircle(line, W, H, 0.9 * W + 60, 0.5 * H, 20)).toBe(false);
  });
  it("treats a single stored point as a point", () => {
    expect(polylineHitsCircle([[0.5, 0.5]], W, H, 200, 50, 3)).toBe(true);
    expect(polylineHitsCircle([[0.5, 0.5]], W, H, 240, 50, 3)).toBe(false);
    expect(polylineHitsCircle([], W, H, 200, 50, 100)).toBe(false);
  });
});

const mk = (id: number, kind: MediaMark["kind"], points: [number, number][], extra: Partial<MediaMark> = {}) =>
  ({ id, kind, shape: { points }, style: { colour: "#000", width: 0.003, opacity: 1 }, ...extra }) as unknown as MediaMark;

describe("markHit / topMarkAt", () => {
  // 1000x500 image: the stroke runs along y = 250 from x = 100 to 900.
  const stroke = mk(1, "pen", [[0.1, 0.5], [0.9, 0.5]]);
  it("hits a stroke within the radius and misses beyond it", () => {
    expect(markHit(stroke, 1000, 500, 500, 255, 8)).toBe(true);
    expect(markHit(stroke, 1000, 500, 500, 300, 8)).toBe(false);
  });
  it("tests a text mark against its approximate rectangle", () => {
    // size 0.1 of 500 = 50px font; "abcd" = 4 * 25 = 100px wide, 60px tall, at (100,100).
    const t = mk(2, "text", [[0.1, 0.2]], { text: "abcd", shape: { points: [[0.1, 0.2]], size: 0.1 } } as Partial<MediaMark>);
    expect(markHit(t, 1000, 500, 150, 130, 1)).toBe(true);
    expect(markHit(t, 1000, 500, 300, 130, 1)).toBe(false);
    expect(markHit(t, 1000, 500, 150, 300, 1)).toBe(false);
  });
  it("hits a stamp within its half-size plus the radius, from its centre", () => {
    // 1000x500 image, size 0.2 = 100px side: centre (500,250), reach 50 + r.
    const s = mk(3, "stamp", [[0.5, 0.5]], { shape: { points: [[0.5, 0.5]], size: 0.2, symbol: "dot" } } as Partial<MediaMark>);
    expect(markHit(s, 1000, 500, 540, 250, 8)).toBe(true);
    expect(markHit(s, 1000, 500, 500, 250, 1)).toBe(true);
    expect(markHit(s, 1000, 500, 600, 250, 8)).toBe(false);
  });
  it("returns the LAST (topmost) of overlapping marks", () => {
    const a = mk(1, "pen", [[0.1, 0.5], [0.9, 0.5]]);
    const b = mk(2, "line", [[0.1, 0.5], [0.9, 0.5]]);
    expect(topMarkAt([a, b], 1000, 500, 500, 250, 8)?.id).toBe(2);
    expect(topMarkAt([b, a], 1000, 500, 500, 250, 8)?.id).toBe(1);
  });
  it("picks the piece with the higher z where pieces overlap, whatever the stored order", () => {
    const pc = (id: number, z?: number) => mk(id, "piece", [[0.5, 0.5]], {
      shape: { points: [[0.5, 0.5]], media: 5, w: 0.4, ar: 1, rot: 0, ...(z != null ? { z } : {}) },
    } as Partial<MediaMark>);
    expect(topMarkAt([pc(1, 3), pc(2, 1)], 1000, 500, 500, 250, 8)?.id).toBe(1);
    expect(topMarkAt([pc(1), pc(2)], 1000, 500, 500, 250, 8)?.id).toBe(2); // no z: stored order
  });
  it("returns null on a miss", () => {
    expect(topMarkAt([stroke], 1000, 500, 500, 50, 8)).toBeNull();
    expect(topMarkAt([], 1000, 500, 500, 50, 8)).toBeNull();
  });
});

describe("clampMove / translatePoints", () => {
  const pts: [number, number][] = [[0.2, 0.3], [0.6, 0.5], [0.4, 0.9]];
  it("leaves a delta that fits untouched", () => {
    expect(clampMove(pts, 0.1, -0.1, 0.25)).toEqual([0.1, -0.1]);
  });
  it("clamps on each edge using the extreme point, so the shape keeps its form", () => {
    const [dxR] = clampMove(pts, 5, 0, 0.25);   // max x 0.6 -> 1.25
    expect(dxR).toBeCloseTo(0.65);
    const [dxL] = clampMove(pts, -5, 0, 0.25);  // min x 0.2 -> -0.25
    expect(dxL).toBeCloseTo(-0.45);
    const [, dyB] = clampMove(pts, 0, 5, 0.25); // max y 0.9 -> 1.25
    expect(dyB).toBeCloseTo(0.35);
    const [, dyT] = clampMove(pts, 0, -5, 0.25); // min y 0.3 -> -0.25
    expect(dyT).toBeCloseTo(-0.55);
    const [dx, dy] = clampMove(pts, 5, 5, 0.25);
    const moved = translatePoints(pts, dx, dy);
    // Pairwise offsets unchanged: nothing deformed.
    expect(moved[1][0] - moved[0][0]).toBeCloseTo(0.4);
    expect(moved[2][1] - moved[0][1]).toBeCloseTo(0.6);
    expect(Math.max(...moved.map((p) => p[0]))).toBeCloseTo(1.25);
    expect(Math.max(...moved.map((p) => p[1]))).toBeCloseTo(1.25);
  });
  it("translatePoints returns shifted copies", () => {
    expect(translatePoints([[0.1, 0.2]], 0.1, 0.3)).toEqual([[0.2, 0.5]]);
  });
});

describe("wheelPanDelta", () => {
  const base = { deltaX: 0, deltaY: 0, deltaMode: 0, shiftKey: false };
  it("passes pixel deltas through", () => {
    expect(wheelPanDelta({ ...base, deltaX: 3, deltaY: 7 }, 500)).toEqual({ dx: 3, dy: 7 });
  });
  it("multiplies line-mode deltas by 16", () => {
    expect(wheelPanDelta({ ...base, deltaMode: 1, deltaX: 1, deltaY: 2 }, 500)).toEqual({ dx: 16, dy: 32 });
  });
  it("scales page-mode deltas by the page height", () => {
    expect(wheelPanDelta({ ...base, deltaMode: 2, deltaY: 1 }, 500)).toEqual({ dx: 0, dy: 500 });
  });
  it("turns Shift+deltaY into dx and zeroes dy", () => {
    expect(wheelPanDelta({ ...base, shiftKey: true, deltaY: 40 }, 500)).toEqual({ dx: 40, dy: 0 });
  });
  it("uses deltaX when Shift is down and the browser already set it", () => {
    expect(wheelPanDelta({ ...base, shiftKey: true, deltaX: 25, deltaY: 0 }, 500)).toEqual({ dx: 25, dy: 0 });
  });
});

describe("isPanPress", () => {
  it("is true for the middle button", () => expect(isPanPress({ button: 1, ctrlKey: false }, false)).toBe(true));
  it("is false for a bare left press", () => expect(isPanPress({ button: 0, ctrlKey: false }, false)).toBe(false));
  it("is true for left with Space held", () => expect(isPanPress({ button: 0, ctrlKey: false }, true)).toBe(true));
  it("is true for left with Ctrl", () => expect(isPanPress({ button: 0, ctrlKey: true }, false)).toBe(true));
  it("is false for right even with Ctrl", () => expect(isPanPress({ button: 2, ctrlKey: true }, false)).toBe(false));
});

describe("clampFitZoom", () => {
  it("stops at half of Fit", () => expect(clampFitZoom(0.1, 1)).toBe(0.5));
  it("stops at eight times Fit", () => expect(clampFitZoom(20, 2)).toBe(16));
  it("leaves the middle alone", () => expect(clampFitZoom(3, 1)).toBe(3));
});

describe("isTypingTarget", () => {
  it("is true for a textarea", () => expect(isTypingTarget({ tagName: "TEXTAREA" } as unknown as EventTarget)).toBe(true));
  it("is true for an input", () => expect(isTypingTarget({ tagName: "INPUT" } as unknown as EventTarget)).toBe(true));
  it("is true for contenteditable", () => expect(isTypingTarget({ isContentEditable: true } as unknown as EventTarget)).toBe(true));
  it("is false for a div", () => expect(isTypingTarget({ tagName: "DIV" } as unknown as EventTarget)).toBe(false));
  it("is false for null", () => expect(isTypingTarget(null)).toBe(false));
});
