import { describe, expect, it } from "vitest";
import {
  exportBounds,
  fitCanvasLimits,
  fitView,
  initialPlacement,
  layerCorners,
  layerToBg,
  bgToLayer,
} from "./geometry";
import type { Background, Layer } from "./types";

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

function mkBg(w: number, h: number): Background {
  return {
    id: "bg",
    label: "bg",
    srcW: w,
    srcH: h,
    crop: { x: 0, y: 0, w, h },
    flipX: false,
    w,
    h,
    opacity: 1,
    visible: true,
  };
}

function expectPt(a: { x: number; y: number }, x: number, y: number) {
  expect(a.x).toBeCloseTo(x, 6);
  expect(a.y).toBeCloseTo(y, 6);
}

describe("layerToBg / bgToLayer", () => {
  it("translates", () => {
    expectPt(layerToBg(mk({ cx: 10, cy: 20 }), { x: 50, y: 25 }), 60, 45);
  });
  it("rotates clockwise on screen", () => {
    expectPt(layerToBg(mk({ rot: 90 }), { x: 50, y: 0 }), 0, 50);
  });
  it("flips X", () => {
    expectPt(layerToBg(mk({ flipX: true }), { x: 50, y: 0 }), -50, 0);
  });
  it("round-trips", () => {
    const l = mk({
      sx: 2,
      sy: 0.5,
      rot: 33,
      flipX: true,
      cx: 7,
      cy: -3,
      crop: { x: 10, y: 5, w: 60, h: 30 },
    });
    for (const p of [
      { x: 0, y: 0 },
      { x: 13, y: -40 },
      { x: -77.5, y: 21 },
    ]) {
      const back = layerToBg(l, bgToLayer(l, p));
      expectPt(back, p.x, p.y);
    }
  });
});

describe("layerCorners", () => {
  it("scales the full image", () => {
    expectPt(layerCorners(mk({ sx: 2 }))[0], -100, -25);
  });
  it("uses crop size, not source size", () => {
    const c = layerCorners(mk({ crop: { x: 0, y: 0, w: 40, h: 10 } }));
    expectPt(c[0], -20, -5);
    expectPt(c[2], 20, 5);
  });
});

describe("exportBounds", () => {
  const bg = mkBg(100, 50);
  it("grows to include a visible layer", () => {
    const l = mk({ cx: 100, cy: 25, crop: { x: 0, y: 0, w: 20, h: 20 } });
    expect(exportBounds({ background: bg, layers: [l] })).toEqual({
      x: 0,
      y: 0,
      w: 110,
      h: 50,
    });
  });
  it("ignores hidden layers", () => {
    const l = mk({
      cx: 100,
      cy: 25,
      visible: false,
      crop: { x: 0, y: 0, w: 20, h: 20 },
    });
    expect(exportBounds({ background: bg, layers: [l] })).toEqual({
      x: 0,
      y: 0,
      w: 100,
      h: 50,
    });
  });
  it("floors the minimum", () => {
    const l = mk({ cx: -10.4, cy: 25, crop: { x: 0, y: 0, w: 20, h: 20 } });
    expect(exportBounds({ background: bg, layers: [l] }).x).toBe(-21);
  });
});

describe("fitCanvasLimits", () => {
  it("limits a long side", () => {
    expect(fitCanvasLimits(20000, 1000)).toEqual({
      w: 16384,
      h: 819,
      reduced: true,
    });
  });
  it("limits area", () => {
    const r = fitCanvasLimits(12000, 12000);
    expect(r.w * r.h).toBeLessThanOrEqual(1e8);
    expect(r.reduced).toBe(true);
  });
  it("leaves small sizes alone", () => {
    expect(fitCanvasLimits(800, 600)).toEqual({ w: 800, h: 600, reduced: false });
  });
});

describe("initialPlacement", () => {
  const bg = mkBg(900, 600);
  const at = { x: 450, y: 300 };
  it("fits longer side to a third of the shorter bg side", () => {
    const p = initialPlacement(600, 300, bg, at);
    expect(p.sx).toBeCloseTo(200 / 600, 9);
    expect(p.sy).toBeCloseTo(200 / 600, 9);
    expect(p.cx).toBe(450);
    expect(p.cy).toBe(300);
  });
  it("never enlarges", () => {
    const p = initialPlacement(50, 40, bg, at);
    expect(p.sx).toBe(1);
    expect(p.sy).toBe(1);
  });
  it("uses scale 1 without a background", () => {
    expect(initialPlacement(600, 300, null, at)).toEqual({
      cx: 450,
      cy: 300,
      sx: 1,
      sy: 1,
    });
  });
});

describe("fitView", () => {
  it("fits background plus frame, centred", () => {
    const v = fitView(mkBg(100, 100), 300, 300);
    expect(v.scale).toBeCloseTo(2, 9);
    expectPt({ x: 0 * v.scale + v.offset.x, y: 0 * v.scale + v.offset.y }, 50, 50);
  });
});
