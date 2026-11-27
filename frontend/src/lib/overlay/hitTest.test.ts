import { describe, expect, it } from "vitest";
import { pickLayer } from "./hitTest";
import type { Layer } from "./types";

function mk(p: Partial<Layer> = {}): Layer {
  return {
    id: "l",
    label: "l",
    srcW: 100,
    srcH: 50,
    cx: 100,
    cy: 100,
    sx: 1,
    sy: 1,
    rot: 0,
    opacity: 1,
    blend: "normal",
    crop: { x: 10, y: 0, w: 40, h: 20 },
    flipX: false,
    visible: true,
    ...p,
  };
}

const opaque = () => 255;
const A = mk({ id: "A" });
const B = mk({ id: "B" });
const p = { x: 110, y: 100 };

describe("pickLayer", () => {
  it("picks the topmost opaque layer", () => {
    expect(pickLayer([A, B], p, opaque)).toBe("B");
  });

  it("falls through a transparent pixel of the top layer", () => {
    const alphaAt = (id: string) => (id === "B" ? 0 : 255);
    expect(pickLayer([A, B], p, alphaAt)).toBe("A");
  });

  it("treats alpha below the threshold as transparent and at it as a hit", () => {
    expect(pickLayer([A, B], p, (id) => (id === "B" ? 15 : 255))).toBe("A");
    expect(pickLayer([A, B], p, (id) => (id === "B" ? 16 : 255))).toBe("B");
  });

  it("skips hidden layers", () => {
    expect(pickLayer([A, mk({ id: "B", visible: false })], p, opaque)).toBe("A");
  });

  it("returns null outside every layer", () => {
    expect(pickLayer([A, B], { x: 500, y: 500 }, opaque)).toBeNull();
  });

  it("maps to source pixels via crop offset, and mirrors x when flipped", () => {
    const calls: [string, number, number][] = [];
    const rec = (id: string, x: number, y: number) => {
      calls.push([id, x, y]);
      return 255;
    };
    pickLayer([mk({ id: "B" })], p, rec);
    pickLayer([mk({ id: "F", flipX: true })], p, rec);
    // local (10,0): src = crop.x + w/2 + 10 = 40 ; flipped: 10 + 20 - 10 = 20
    expect(calls).toEqual([
      ["B", 40, 10],
      ["F", 20, 10],
    ]);
  });
});
