import { describe, expect, it } from "vitest";
import { STAMP_GEOMETRY, STAMP_SYMBOLS, type Primitive } from "./stamps";

/** Axis-aligned extent of a primitive, including half its stroke. */
function extent(p: Primitive): [number, number, number, number] {
  const hw = (p.stroke ? p.width ?? 0 : 0) / 2;
  if (p.t === "circle") return [p.cx - p.r - hw, p.cy - p.r - hw, p.cx + p.r + hw, p.cy + p.r + hw];
  if (p.t === "rect") return [p.x - hw, p.y - hw, p.x + p.w + hw, p.y + p.h + hw];
  const xs = p.points.map((q) => q[0]), ys = p.points.map((q) => q[1]);
  return [Math.min(...xs) - hw, Math.min(...ys) - hw, Math.max(...xs) + hw, Math.max(...ys) + hw];
}

describe("stamp symbols", () => {
  it("are exactly the server's seven, in order", () => {
    expect([...STAMP_SYMBOLS]).toEqual(
      ["circle-white", "circle-black", "square", "cross", "dot", "star", "tick"]);
    expect(Object.keys(STAMP_GEOMETRY).sort()).toEqual([...STAMP_SYMBOLS].sort());
  });

  it("draws white and black circles at the same size", () => {
    const w = STAMP_GEOMETRY["circle-white"][0], b = STAMP_GEOMETRY["circle-black"][0];
    if (w.t !== "circle" || b.t !== "circle") throw new Error("expected circles");
    expect(w.r).toBe(b.r);
    expect(w.width).toBe(b.width);
  });

  it("keeps every primitive inside the 0..100 box", () => {
    for (const s of STAMP_SYMBOLS) {
      for (const p of STAMP_GEOMETRY[s]) {
        const [x0, y0, x1, y1] = extent(p);
        expect([s, x0 >= 0, y0 >= 0, x1 <= 100, y1 <= 100]).toEqual([s, true, true, true, true]);
      }
    }
  });

  it("has a ten-point star", () => {
    const p = STAMP_GEOMETRY.star[0];
    if (p.t !== "poly") throw new Error("expected poly");
    expect(p.points).toHaveLength(10);
    expect(p.points[0][0]).toBeCloseTo(50);
    expect(p.points[0][1]).toBeCloseTo(4);
  });
});


describe("circle-white", () => {
  it("is a ring with no fill, so a number underneath shows through", () => {
    const [w] = STAMP_GEOMETRY["circle-white"];
    expect(w.t === "circle" && w.fill).toBeFalsy();
    expect(w.t === "circle" && w.stroke).toBe("colour");
  });
});
