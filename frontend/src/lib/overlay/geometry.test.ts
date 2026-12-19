import { describe, expect, it } from "vitest";
import {
  exportBounds,
  fitCanvasLimits,
  fitView,
  initialPlacement,
  layerBounds,
  layerCorners,
  layerToBg,
  bgToLayer,
  handlePoints,
  handleAt,
  dragLayer,
  nudge,
  setCrop,
  promoteToBackground,
  normalizeDeg,
  scaleFromPercent,
  resetTransform,
  HANDLE_PX,
  ROTATE_OFFSET_PX,
} from "./geometry";
import type { Background, Handle, Layer } from "./types";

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
  it("scales before rotating", () => {
    expectPt(layerToBg(mk({ sx: 2, rot: 90 }), { x: 50, y: 0 }), 0, 100);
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
  it("centres a non-square background", () => {
    const v = fitView(mkBg(200, 100), 300, 300);
    expect(v.scale).toBeCloseTo(1, 9);
    expectPt({ x: 0 * v.scale + v.offset.x, y: 0 * v.scale + v.offset.y }, 50, 100);
  });
  it("fit with no layers is unchanged", () => {
    const s = Math.min(800 / 1500, 600 / 750);
    const expected = { scale: s, offset: { x: 400 - 500 * s, y: 300 - 250 * s } };
    expect(fitView(mkBg(1000, 500), 800, 600, [])).toEqual(expected);
    expect(fitView(mkBg(1000, 500), 800, 600)).toEqual(expected);
  });
  it("hidden layers do not widen the fit", () => {
    const bg = mkBg(1000, 500);
    expect(fitView(bg, 800, 600, [mk({ cx: 5000, visible: false })])).toEqual(
      fitView(bg, 800, 600, []),
    );
  });
  it("a layer beyond the frame widens the fit", () => {
    const bg = mkBg(1000, 500);
    const base = fitView(bg, 800, 600, []);
    const l = mk({ cx: 3000 });
    const v = fitView(bg, 800, 600, [l]);
    expect(v.scale).toBeLessThan(base.scale);
    const b = layerBounds(l);
    const right = (b.x + b.w) * v.scale + v.offset.x;
    const left = -250 * v.scale + v.offset.x;
    expect(right).toBeLessThanOrEqual(800);
    expect(left).toBeGreaterThanOrEqual(0);
  });
});

const ident = { scale: 1, offset: { x: 0, y: 0 } };
const HANDLES: Exclude<Handle, "body">[] = [
  "nw", "n", "ne", "e", "se", "s", "sw", "w", "rotate",
];
const dist = (a: { x: number; y: number }, b: { x: number; y: number }) =>
  Math.hypot(a.x - b.x, a.y - b.y);

describe("handlePoints / handleAt", () => {
  const l = mk({
    sx: 2,
    sy: 0.5,
    rot: 33,
    cx: 300,
    cy: 200,
    crop: { x: 10, y: 5, w: 60, h: 30 },
  });
  const view = { scale: 1.5, offset: { x: 20, y: -10 } };
  it("places the rotate handle beyond the top midpoint along up", () => {
    const hp = handlePoints(mk({ cx: 100, cy: 100 }), ident);
    // crop 100x50 at rot 0: top midpoint (100, 75); up is -y
    expectPt(hp.n, 100, 75);
    expectPt(hp.rotate, 100, 75 - ROTATE_OFFSET_PX);
    const hr = handlePoints(l, view);
    expect(dist(hr.rotate, hr.n)).toBeCloseTo(ROTATE_OFFSET_PX, 6);
  });
  it("hit-tests every handle on a scaled, rotated, cropped layer", () => {
    const hp = handlePoints(l, view);
    for (const h of HANDLES) {
      expect(handleAt(l, view, hp[h])).toBe(h);
    }
  });
  it("returns body at the centre and null far away", () => {
    const c = {
      x: l.cx * view.scale + view.offset.x,
      y: l.cy * view.scale + view.offset.y,
    };
    expect(handleAt(l, view, c)).toBe("body");
    expect(handleAt(l, view, { x: c.x + 5000, y: c.y })).toBeNull();
    expect(HANDLE_PX).toBeGreaterThan(0);
  });
});

describe("dragLayer", () => {
  const l = mk({ cx: 40, cy: 30, rot: 30 });
  it("never moves the centre except for body", () => {
    for (const h of HANDLES) {
      const r = dragLayer(l, h, { x: 100, y: 60 }, { x: 130, y: 90 }, { shift: false });
      expect(r.cx).toBe(40);
      expect(r.cy).toBe(30);
    }
  });
  it("scales uniformly from a corner", () => {
    const s = mk({ cx: 0, cy: 0 });
    const r = dragLayer(s, "se", { x: 10, y: 0 }, { x: 20, y: 0 }, { shift: false });
    expect(r.sx).toBeCloseTo(2, 9);
    expect(r.sy).toBeCloseTo(2, 9);
  });
  it("stretches one axis from a side", () => {
    const r = dragLayer(
      mk(),
      "e",
      { x: 50, y: 0 },
      { x: 100, y: 40 },
      { shift: false },
    );
    expect(r.sx).toBeCloseTo(2, 9);
    expect(r.sy).toBe(1);
  });
  it("stretches vertically from n/s using the local y axis", () => {
    const r = dragLayer(
      mk({ rot: 90 }),
      "s",
      { x: -20, y: 0 },
      { x: -60, y: 0 },
      { shift: false },
    );
    expect(r.sy).toBeCloseTo(3, 9);
    expect(r.sx).toBe(1);
  });
  it("rotates by the angle swept", () => {
    const r = dragLayer(
      mk(),
      "rotate",
      { x: 50, y: 0 },
      { x: 0, y: 50 },
      { shift: false },
    );
    expect(r.rot).toBeCloseTo(90, 6);
  });
  it("snaps rotation to 15 degrees with shift", () => {
    const a = 50 * (Math.PI / 180);
    const to = { x: 10 * Math.cos(a), y: 10 * Math.sin(a) };
    const free = dragLayer(mk(), "rotate", { x: 10, y: 0 }, to, { shift: false });
    const snap = dragLayer(mk(), "rotate", { x: 10, y: 0 }, to, { shift: true });
    expect(free.rot).toBeCloseTo(50, 6);
    expect(snap.rot).toBeCloseTo(45, 6);
  });
  it("floors scale at 0.01", () => {
    const r = dragLayer(
      mk({ cx: 0, cy: 0 }),
      "se",
      { x: 100, y: 0 },
      { x: 0.0001, y: 0 },
      { shift: false },
    );
    expect(r.sx).toBe(0.01);
    expect(r.sy).toBe(0.01);
  });
  it("moves the body by the pointer delta", () => {
    const r = dragLayer(l, "body", { x: 5, y: 5 }, { x: 12, y: 1 }, { shift: false });
    expect(r.cx).toBe(47);
    expect(r.cy).toBe(26);
  });
});

describe("nudge", () => {
  it("converts screen px to background px", () => {
    expect(nudge(mk(), 1, 0, { scale: 4, offset: { x: 0, y: 0 } }).cx).toBeCloseTo(0.25, 9);
    expect(nudge(mk(), 1, 0, { scale: 0.5, offset: { x: 0, y: 0 } }).cx).toBeCloseTo(2, 9);
    expect(nudge(mk(), 0, -2, { scale: 4, offset: { x: 0, y: 0 } }).cy).toBeCloseTo(-0.5, 9);
  });
});

describe("setCrop", () => {
  const base = mk({
    srcW: 100,
    srcH: 100,
    cx: 50,
    cy: 50,
    crop: { x: 0, y: 0, w: 100, h: 100 },
  });
  it("keeps visible content in place", () => {
    const r = setCrop(base, { x: 50, y: 0, w: 50, h: 100 });
    expect(r.cx).toBeCloseTo(75, 9);
    expect(r.cy).toBeCloseTo(50, 9);
    expect(r.crop).toEqual({ x: 50, y: 0, w: 50, h: 100 });
  });
  it("accounts for scale", () => {
    const r = setCrop({ ...base, sx: 2 }, { x: 50, y: 0, w: 50, h: 100 });
    expect(r.cx).toBeCloseTo(100, 9);
  });
  it("accounts for a flip", () => {
    const r = setCrop({ ...base, flipX: true }, { x: 50, y: 0, w: 50, h: 100 });
    expect(r.cx).toBeCloseTo(25, 9);
  });
});

describe("promoteToBackground", () => {
  const oldBg = mkBg(200, 100);
  const P = mk({
    id: "P",
    srcW: 50,
    srcH: 50,
    cx: 100,
    cy: 50,
    sx: 2,
    sy: 2,
    crop: { x: 0, y: 0, w: 50, h: 50 },
  });
  const M = mk({ id: "M", cx: 150, cy: 50 });
  it("re-bases the scene on the promoted layer", () => {
    const r = promoteToBackground({ background: oldBg, layers: [P, M] }, "P");
    expect(r.background?.id).toBe("P");
    expect(r.background?.w).toBe(50);
    expect(r.background?.h).toBe(50);
    expect(r.layers.map((x) => x.id)).toEqual(["bg", "M"]);
    const m = r.layers[1];
    expectPt({ x: m.cx, y: m.cy }, 50, 25);
    expect(m.sx).toBeCloseTo(0.5, 9);
    const old = r.layers[0];
    expectPt({ x: old.cx, y: old.cy }, 25, 25);
    expect(old.sx).toBeCloseTo(0.5, 9);
    expect(old.sy).toBeCloseTo(0.5, 9);
  });
  it("keeps a layer's world position when the promoted layer is rotated and flipped", () => {
    const Pf = mk({
      id: "P",
      srcW: 50,
      srcH: 50,
      cx: 100,
      cy: 50,
      sx: 2,
      sy: 2,
      rot: 40,
      flipX: true,
      crop: { x: 0, y: 0, w: 50, h: 50 },
    });
    const Mr = mk({ id: "M", cx: 130, cy: 70, rot: 15, sx: 1.5, sy: 1.5 });
    const r = promoteToBackground({ background: oldBg, layers: [Pf, Mr] }, "P");
    const m = r.layers[1];
    for (const p of [{ x: 10, y: -5 }, { x: -30, y: 12 }]) {
      const world = layerToBg(Mr, p);
      const lp = bgToLayer(Pf, world);
      expectPt(layerToBg(m, p), -lp.x + 25, lp.y + 25);
    }
  });
});

describe("normalizeDeg", () => {
  it("maps into (−180, 180]", () => {
    expect(normalizeDeg(0)).toBe(0);
    expect(normalizeDeg(180)).toBe(180);
    expect(normalizeDeg(-180)).toBe(180);
    expect(normalizeDeg(181)).toBe(-179);
    expect(normalizeDeg(-181)).toBe(179);
    expect(normalizeDeg(725)).toBe(5);
    expect(normalizeDeg(-725)).toBe(-5);
    expect(normalizeDeg(540)).toBe(180);
  });
});

describe("scaleFromPercent", () => {
  const cur = { sx: 0.5, sy: 1.5 };
  it("unlocked changes only its own axis", () => {
    expect(scaleFromPercent("x", 80, false, cur, 3)).toEqual({ sx: 0.8, sy: 1.5 });
    expect(scaleFromPercent("y", 80, false, cur, 3)).toEqual({ sx: 0.5, sy: 0.8 });
  });
  it("locked keeps the given ratio sy/sx", () => {
    const a = scaleFromPercent("x", 80, true, cur, 3);
    expect(a.sx).toBeCloseTo(0.8);
    expect(a.sy).toBeCloseTo(2.4);
    const b = scaleFromPercent("y", 90, true, cur, 3);
    expect(b.sx).toBeCloseTo(0.3);
    expect(b.sy).toBeCloseTo(0.9);
  });
  it("never goes below the minimum scale", () => {
    expect(scaleFromPercent("x", 0, false, cur, 3).sx).toBeGreaterThan(0);
    expect(scaleFromPercent("x", 0, true, cur, 0.5).sy).toBeGreaterThan(0);
  });
});

describe("resetTransform", () => {
  it("clears rotation and restores the new-layer size, keeping the rest", () => {
    const bg: Background = {
      id: "bg", label: "bg", srcW: 900, srcH: 600, crop: { x: 0, y: 0, w: 900, h: 600 },
      flipX: false, w: 900, h: 600, opacity: 1, visible: true,
    };
    const l = mk({
      srcW: 400, srcH: 100, crop: { x: 0, y: 0, w: 400, h: 100 }, rot: 33, sx: 2, sy: 0.7, cx: 5, cy: 6,
    });
    // longer side 400 → a third of 600 = 200 → 0.5
    expect(resetTransform(l, bg)).toEqual({ rot: 0, sx: 0.5, sy: 0.5 });
  });
  it("sizes a cropped layer by its crop, not its whole source", () => {
    const bg: Background = {
      id: "bg", label: "bg", srcW: 900, srcH: 600, crop: { x: 0, y: 0, w: 900, h: 600 },
      flipX: false, w: 900, h: 600, opacity: 1, visible: true,
    };
    const l = mk({ srcW: 2000, srcH: 1000, crop: { x: 300, y: 200, w: 400, h: 150 }, rot: 10, sx: 3, sy: 3 });
    // crop's longer side 400 → 200 / 400 = 0.5 (the whole source would give 0.1)
    expect(resetTransform(l, bg)).toEqual({ rot: 0, sx: 0.5, sy: 0.5 });
  });
});
