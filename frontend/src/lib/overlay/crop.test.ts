import { describe, expect, it } from "vitest";
import {
  bgToCropSource, cropHandleAt, cropHandlePoints, cropSourceToBg, dragCrop, fullCrop, isFullCrop,
  sceneForCanvas,
} from "./crop";
import type { Layer } from "./types";

function mk(p: Partial<Layer> = {}): Layer {
  return {
    id: "l", label: "l", srcW: 100, srcH: 50, cx: 200, cy: 100, sx: 2, sy: 3, rot: 0,
    opacity: 1, blend: "normal", crop: { x: 0, y: 0, w: 100, h: 50 }, flipX: false, visible: true,
    ...p,
  };
}
const close = (a: { x: number; y: number }, b: { x: number; y: number }) => {
  expect(a.x).toBeCloseTo(b.x, 9);
  expect(a.y).toBeCloseTo(b.y, 9);
};
const view = { scale: 0.5, offset: { x: 10, y: 20 } };

describe("crop-mode frame", () => {
  it("ignores rotation, keeps scale, and pins the applied crop's centre at (cx, cy)", () => {
    const l = mk({ rot: 37, crop: { x: 20, y: 10, w: 40, h: 20 } });
    close(cropSourceToBg(l, { x: 40, y: 20 }), { x: 200, y: 100 }); // crop centre
    close(cropSourceToBg(l, { x: 0, y: 0 }), { x: 200 - 40 * 2, y: 100 - 20 * 3 });
    close(cropSourceToBg(l, { x: 100, y: 50 }), { x: 200 + 60 * 2, y: 100 + 30 * 3 });
  });

  it("mirrors x when flipped", () => {
    const l = mk({ flipX: true });
    close(cropSourceToBg(l, { x: 0, y: 0 }), { x: 200 + 50 * 2, y: 100 - 25 * 3 });
  });

  it("bgToCropSource is the exact inverse", () => {
    for (const l of [mk(), mk({ flipX: true, rot: 90, crop: { x: 5, y: 7, w: 30, h: 11 } })]) {
      const p = { x: 13.5, y: 41.25 };
      close(bgToCropSource(l, cropSourceToBg(l, p)), p);
    }
  });
});

describe("fullCrop / isFullCrop", () => {
  it("is the whole image", () => {
    const l = mk();
    expect(fullCrop(l)).toEqual({ x: 0, y: 0, w: 100, h: 50 });
    expect(isFullCrop(l, { x: 0, y: 0, w: 100, h: 50 })).toBe(true);
    expect(isFullCrop(l, { x: 0, y: 0, w: 99, h: 50 })).toBe(false);
    expect(isFullCrop(l, { x: 1, y: 0, w: 100, h: 50 })).toBe(false);
  });
});

describe("cropHandlePoints / cropHandleAt", () => {
  const l = mk();
  const rect = { x: 10, y: 10, w: 50, h: 20 };
  it("puts corners and sides on the rect, in screen px", () => {
    const hp = cropHandlePoints(l, rect, view);
    // source (10,10) → bg (200 - 40*2, 100 - 15*3) = (120, 55) → screen (70, 47.5)
    close(hp.nw, { x: 70, y: 47.5 });
    // source (60,30) → bg (220, 115) → screen (120, 77.5)
    close(hp.se, { x: 120, y: 77.5 });
    close(hp.n, { x: 95, y: 47.5 });
    close(hp.w, { x: 70, y: 62.5 });
  });

  it("names source edges, so a flipped layer's w handle is on the screen right", () => {
    const hp = cropHandlePoints(mk({ flipX: true }), rect, view);
    expect(hp.w.x).toBeGreaterThan(hp.e.x);
  });

  it("finds corners before sides, body inside, null outside", () => {
    const hp = cropHandlePoints(l, rect, view);
    expect(cropHandleAt(l, rect, view, hp.ne)).toBe("ne");
    expect(cropHandleAt(l, rect, view, { x: hp.s.x + 2, y: hp.s.y })).toBe("s");
    expect(cropHandleAt(l, rect, view, { x: 100, y: 60 })).toBe("body");
    expect(cropHandleAt(l, rect, view, { x: 140, y: 60 })).toBeNull();
  });
});

describe("dragCrop", () => {
  const start = { x: 10, y: 10, w: 50, h: 20 };
  const drag = (h: Parameters<typeof dragCrop>[1], dx: number, dy: number) =>
    dragCrop(start, h, { x: 30, y: 20 }, { x: 30 + dx, y: 20 + dy }, 100, 50);

  it("moves only the dragged edges", () => {
    expect(drag("e", 5, 9)).toEqual({ x: 10, y: 10, w: 55, h: 20 });
    expect(drag("w", 5, 9)).toEqual({ x: 15, y: 10, w: 45, h: 20 });
    expect(drag("n", 5, -4)).toEqual({ x: 10, y: 6, w: 50, h: 24 });
    expect(drag("s", 5, 4)).toEqual({ x: 10, y: 10, w: 50, h: 24 });
    expect(drag("nw", -3, -4)).toEqual({ x: 7, y: 6, w: 53, h: 24 });
    expect(drag("se", 3, 4)).toEqual({ x: 10, y: 10, w: 53, h: 24 });
  });

  it("rounds to whole source px", () => {
    expect(drag("e", 2.6, 0)).toEqual({ x: 10, y: 10, w: 53, h: 20 });
  });

  it("clamps to the image", () => {
    expect(drag("nw", -50, -50)).toEqual({ x: 0, y: 0, w: 60, h: 30 });
    expect(drag("se", 500, 500)).toEqual({ x: 10, y: 10, w: 90, h: 40 });
  });

  it("keeps at least 1 source px, even when dragged past the opposite edge", () => {
    expect(drag("e", -200, 0)).toEqual({ x: 10, y: 10, w: 1, h: 20 });
    expect(drag("w", 200, 0)).toEqual({ x: 59, y: 10, w: 1, h: 20 });
    expect(drag("n", 0, 200)).toEqual({ x: 10, y: 29, w: 50, h: 1 });
    expect(drag("s", 0, -200)).toEqual({ x: 10, y: 10, w: 50, h: 1 });
  });

  it("body moves the rect at its size, stopping at the image edges", () => {
    expect(drag("body", 7, -3)).toEqual({ x: 17, y: 7, w: 50, h: 20 });
    expect(drag("body", 500, 500)).toEqual({ x: 50, y: 30, w: 50, h: 20 });
    expect(drag("body", -500, -500)).toEqual({ x: 0, y: 0, w: 50, h: 20 });
  });
});

describe("sceneForCanvas", () => {
  const scene = { background: null, layers: [mk({ id: "a" }), mk({ id: "b" })] };
  it("is the scene itself outside crop mode or with no layer selected", () => {
    expect(sceneForCanvas(scene, "a", false)).toBe(scene);
    expect(sceneForCanvas(scene, null, true)).toBe(scene);
  });
  it("hides only the layer being cropped", () => {
    const s = sceneForCanvas(scene, "b", true);
    expect(s.layers.map((l) => [l.id, l.visible])).toEqual([["a", true], ["b", false]]);
    expect(scene.layers[1].visible).toBe(true);
  });
});
