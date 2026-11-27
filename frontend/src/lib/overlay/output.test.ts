import { describe, expect, it } from "vitest";
import { exportCheck } from "./output";
import { exportBounds } from "./geometry";
import type { Background, Layer, Scene } from "./types";

function mk(p: Partial<Layer> = {}): Layer {
  return {
    id: "l",
    label: "l",
    srcW: 100,
    srcH: 50,
    cx: 0,
    cy: 0,
    sx: 1,
    sy: 1,
    rot: 0,
    opacity: 1,
    blend: "normal",
    crop: { x: 0, y: 0, w: 100, h: 50 },
    flipX: false,
    visible: true,
    ...p,
  };
}
const bg: Background = {
  id: "bg",
  label: "bg",
  srcW: 200,
  srcH: 100,
  crop: { x: 0, y: 0, w: 200, h: 100 },
  flipX: false,
  w: 200,
  h: 100,
  opacity: 1,
  visible: true,
};

describe("exportCheck", () => {
  it("is ok with exportBounds when within limits", () => {
    const scene: Scene = { background: bg, layers: [mk({ cx: 100, cy: 50 })] };
    expect(exportCheck(scene)).toEqual({ ok: true, bounds: exportBounds(scene) });
  });

  it("refuses an oversize export naming the furthest layers only", () => {
    const scene: Scene = {
      background: bg,
      layers: [
        mk({ id: "a", label: "near", cx: 100, cy: 50 }),
        mk({ id: "b", label: "far", cx: 20000, cy: 50 }),
        mk({ id: "c", label: "farther", cx: 30000, cy: 50, visible: false }),
      ],
    };
    const r = exportCheck(scene);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.message).toContain("Too large to save (20050×100)");
    expect(r.message).toContain("far");
    expect(r.message).not.toContain("near");
    expect(r.message).not.toContain("farther");
  });

  it("lists up to 3 labels, furthest first", () => {
    const layers = [1, 2, 3, 4].map((i) =>
      mk({ id: `l${i}`, label: `L${i}`, cx: 17000 + i * 1000, cy: 50 }),
    );
    const scene: Scene = { background: bg, layers: [layers[1], layers[3], layers[0], layers[2]] };
    const r = exportCheck(scene);
    if (r.ok) throw new Error("expected refusal");
    expect(r.message).toMatch(/: L4, L3, L2$/);
  });

  it("reports nothing to save for an empty scene", () => {
    expect(exportCheck({ background: null, layers: [] })).toEqual({
      ok: false,
      message: "Nothing to save",
    });
  });
});
