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

const A = mk({ id: "A" });
const B = mk({ id: "B" });
const p = { x: 110, y: 100 };

describe("pickLayer", () => {
  it("picks the topmost layer whose box contains the point", () => {
    expect(pickLayer([A, B], p, {})).toBe("B");
  });

  it("after a layer, picks the next one down, wrapping back to the top", () => {
    const C = mk({ id: "C" });
    expect(pickLayer([A, B, C], p, { after: "C" })).toBe("B");
    expect(pickLayer([A, B, C], p, { after: "B" })).toBe("A");
    expect(pickLayer([A, B, C], p, { after: "A" })).toBe("C");
    expect(pickLayer([A, B], p, { after: "B" })).toBe("A");
    expect(pickLayer([A, B], p, { after: "A" })).toBe("B");
  });

  it("an `after` that is not under the point (or null) picks the topmost", () => {
    const far = mk({ id: "far", cx: 900 });
    expect(pickLayer([A, far, B], p, { after: "far" })).toBe("B");
    expect(pickLayer([A, B], p, { after: "gone" })).toBe("B");
    expect(pickLayer([A, B], p, { after: null })).toBe("B");
  });

  it("skips hidden layers, also when going deeper", () => {
    const hiddenB = mk({ id: "B", visible: false });
    expect(pickLayer([A, hiddenB], p, {})).toBe("A");
    const C = mk({ id: "C" });
    expect(pickLayer([A, hiddenB, C], p, { after: "C" })).toBe("A");
  });

  it("returns null outside every layer", () => {
    expect(pickLayer([A, B], { x: 500, y: 500 }, {})).toBeNull();
    expect(pickLayer([A, B], { x: 500, y: 500 }, { after: "B" })).toBeNull();
  });

  it("the box includes its edges and ignores what the pixels are", () => {
    // crop 40×20 at (100,100): x in [80,120], y in [90,110].
    expect(pickLayer([A], { x: 120, y: 110 }, {})).toBe("A");
    expect(pickLayer([A], { x: 120.01, y: 100 }, {})).toBeNull();
  });

  it("tests the rotated box, not the unrotated one", () => {
    // 40×20 turned 90°: now 20 wide, 40 tall about (100,100).
    const R = mk({ id: "R", rot: 90 });
    expect(pickLayer([R], { x: 100, y: 118 }, {})).toBe("R"); // outside the unrotated box
    expect(pickLayer([R], { x: 118, y: 100 }, {})).toBeNull(); // inside the unrotated box
  });

  it("uses the layer's scale", () => {
    const S = mk({ id: "S", sx: 2 }); // 80 wide on the background
    expect(pickLayer([S], { x: 139, y: 100 }, {})).toBe("S");
    expect(pickLayer([S], { x: 141, y: 100 }, {})).toBeNull();
  });
});
