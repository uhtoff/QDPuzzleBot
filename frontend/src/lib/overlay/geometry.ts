/** Pure geometry for the image-overlay tool. No DOM. */
import type { ViewTransform } from "../canvasMath";
import type {
  Background,
  Bounds,
  Crop,
  Handle,
  Layer,
  Point,
  Scene,
} from "./types";

/** Visual working frame, as a fraction of the background's size each side. */
export const FRAME = 0.25;
export const MAX_SIDE = 16384;
export const MAX_AREA = 100_000_000;
export const HANDLE_PX = 8;
export const ROTATE_OFFSET_PX = 24;

const rad = (deg: number) => (deg * Math.PI) / 180;

/** `local` is source px relative to the crop centre, before flip/scale/rotate.
 *  Rotation is clockwise on screen (y down). */
export function layerToBg(l: Layer, local: Point): Point {
  const x = (l.flipX ? -local.x : local.x) * l.sx;
  const y = local.y * l.sy;
  const c = Math.cos(rad(l.rot));
  const s = Math.sin(rad(l.rot));
  return { x: l.cx + x * c - y * s, y: l.cy + x * s + y * c };
}

/** Exact inverse of layerToBg. */
export function bgToLayer(l: Layer, p: Point): Point {
  const dx = p.x - l.cx;
  const dy = p.y - l.cy;
  const c = Math.cos(rad(l.rot));
  const s = Math.sin(rad(l.rot));
  const x = (dx * c + dy * s) / l.sx;
  const y = (-dx * s + dy * c) / l.sy;
  return { x: l.flipX ? -x : x, y };
}

/** nw, ne, se, sw in background px. */
export function layerCorners(l: Layer): [Point, Point, Point, Point] {
  const hw = l.crop.w / 2;
  const hh = l.crop.h / 2;
  return [
    layerToBg(l, { x: -hw, y: -hh }),
    layerToBg(l, { x: hw, y: -hh }),
    layerToBg(l, { x: hw, y: hh }),
    layerToBg(l, { x: -hw, y: hh }),
  ];
}

export function layerBounds(l: Layer): Bounds {
  const cs = layerCorners(l);
  const xs = cs.map((p) => p.x);
  const ys = cs.map((p) => p.y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

/** Background rect ∪ visible layers' bounds, rounded out to whole pixels. */
export function exportBounds(scene: Scene): Bounds {
  const rects: Bounds[] = [];
  if (scene.background) {
    rects.push({ x: 0, y: 0, w: scene.background.w, h: scene.background.h });
  }
  for (const l of scene.layers) if (l.visible) rects.push(layerBounds(l));
  if (rects.length === 0) return { x: 0, y: 0, w: 0, h: 0 };
  const x0 = Math.floor(Math.min(...rects.map((r) => r.x)));
  const y0 = Math.floor(Math.min(...rects.map((r) => r.y)));
  const x1 = Math.ceil(Math.max(...rects.map((r) => r.x + r.w)));
  const y1 = Math.ceil(Math.max(...rects.map((r) => r.y + r.h)));
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/** Uniform scale-down so both MAX_SIDE and MAX_AREA hold; integer output. */
export function fitCanvasLimits(
  w: number,
  h: number,
): { w: number; h: number; reduced: boolean } {
  const k = Math.min(
    1,
    MAX_SIDE / w,
    MAX_SIDE / h,
    Math.sqrt(MAX_AREA / (w * h)),
  );
  if (k >= 1) return { w, h, reduced: false };
  return {
    w: Math.max(1, Math.floor(w * k)),
    h: Math.max(1, Math.floor(h * k)),
    reduced: true,
  };
}

/** Centre on `at`; longer side ≈ 1/3 of the background's shorter side, never enlarged. */
export function initialPlacement(
  srcW: number,
  srcH: number,
  bg: Background | null,
  at: Point,
): Pick<Layer, "cx" | "cy" | "sx" | "sy"> {
  let s = 1;
  if (bg) {
    const target = Math.min(bg.w, bg.h) / 3;
    s = Math.min(1, target / Math.max(srcW, srcH));
  }
  return { cx: at.x, cy: at.y, sx: s, sy: s };
}

/**
 * Fit the framed background and every visible layer into the viewport,
 * centred on their union.
 */
export function fitView(
  bg: Background,
  frameW: number,
  frameH: number,
  layers: Layer[] = [],
): ViewTransform {
  let x0 = -FRAME * bg.w;
  let y0 = -FRAME * bg.h;
  let x1 = bg.w * (1 + FRAME);
  let y1 = bg.h * (1 + FRAME);
  for (const l of layers) {
    if (!l.visible) continue;
    const b = layerBounds(l);
    x0 = Math.min(x0, b.x);
    y0 = Math.min(y0, b.y);
    x1 = Math.max(x1, b.x + b.w);
    y1 = Math.max(y1, b.y + b.h);
  }
  const scale = Math.min(frameW / (x1 - x0), frameH / (y1 - y0));
  return {
    scale,
    offset: {
      x: frameW / 2 - ((x0 + x1) / 2) * scale,
      y: frameH / 2 - ((y0 + y1) / 2) * scale,
    },
  };
}

const SIDE_HANDLES = ["nw", "n", "ne", "e", "se", "s", "sw", "w"] as const;
const HANDLE_LOCAL: Record<(typeof SIDE_HANDLES)[number], [number, number]> = {
  nw: [-1, -1],
  n: [0, -1],
  ne: [1, -1],
  e: [1, 0],
  se: [1, 1],
  s: [0, 1],
  sw: [-1, 1],
  w: [-1, 0],
};

const toScreen = (p: Point, view: ViewTransform): Point => ({
  x: p.x * view.scale + view.offset.x,
  y: p.y * view.scale + view.offset.y,
});

/** Handle positions in screen px. The rotate handle sits ROTATE_OFFSET_PX
 *  screen px beyond the top-edge midpoint, along the layer's "up". */
export function handlePoints(
  l: Layer,
  view: ViewTransform,
): Record<Exclude<Handle, "body">, Point> {
  const hw = l.crop.w / 2;
  const hh = l.crop.h / 2;
  const out = {} as Record<Exclude<Handle, "body">, Point>;
  for (const h of SIDE_HANDLES) {
    const [kx, ky] = HANDLE_LOCAL[h];
    out[h] = toScreen(layerToBg(l, { x: kx * hw, y: ky * hh }), view);
  }
  const c = toScreen({ x: l.cx, y: l.cy }, view);
  let ux = out.n.x - c.x;
  let uy = out.n.y - c.y;
  const len = Math.hypot(ux, uy);
  if (len < 1e-9) {
    // Degenerate (zero-height crop): fall back to the rotated -y axis.
    const a = rad(l.rot);
    ux = Math.sin(a);
    uy = -Math.cos(a);
  } else {
    ux /= len;
    uy /= len;
  }
  out.rotate = {
    x: out.n.x + ux * ROTATE_OFFSET_PX,
    y: out.n.y + uy * ROTATE_OFFSET_PX,
  };
  return out;
}

/** Rotate first, then corners, then sides; else "body" if inside the rect. */
export function handleAt(
  l: Layer,
  view: ViewTransform,
  screen: Point,
): Handle | null {
  const hp = handlePoints(l, view);
  const order: Exclude<Handle, "body">[] = [
    "rotate",
    "nw",
    "ne",
    "se",
    "sw",
    "n",
    "e",
    "s",
    "w",
  ];
  for (const h of order) {
    if (Math.hypot(screen.x - hp[h].x, screen.y - hp[h].y) <= HANDLE_PX) {
      return h;
    }
  }
  const local = bgToLayer(l, {
    x: (screen.x - view.offset.x) / view.scale,
    y: (screen.y - view.offset.y) / view.scale,
  });
  if (Math.abs(local.x) <= l.crop.w / 2 && Math.abs(local.y) <= l.crop.h / 2) {
    return "body";
  }
  return null;
}

export const MIN_SCALE = 0.01;
const angleDeg = (v: Point) => (Math.atan2(v.y, v.x) * 180) / Math.PI;

/** `from`/`to` are background px. The centre only moves for "body". */
export function dragLayer(
  start: Layer,
  handle: Handle,
  from: Point,
  to: Point,
  opts: { shift: boolean },
): Layer {
  if (handle === "body") {
    return { ...start, cx: start.cx + to.x - from.x, cy: start.cy + to.y - from.y };
  }
  const f = { x: from.x - start.cx, y: from.y - start.cy };
  const t = { x: to.x - start.cx, y: to.y - start.cy };
  if (handle === "rotate") {
    let rot = start.rot + angleDeg(t) - angleDeg(f);
    if (opts.shift) rot = Math.round(rot / 15) * 15;
    return { ...start, rot };
  }
  const a = rad(start.rot);
  const u = { x: Math.cos(a), y: Math.sin(a) };
  const v = { x: -Math.sin(a), y: Math.cos(a) };
  const dot = (p: Point, q: Point) => p.x * q.x + p.y * q.y;
  const ratio = (num: number, den: number) =>
    Math.abs(den) < 1e-9 ? 1 : Math.abs(num) / Math.abs(den);
  let kx = 1;
  let ky = 1;
  if (handle === "e" || handle === "w") {
    kx = ratio(dot(t, u), dot(f, u));
  } else if (handle === "n" || handle === "s") {
    ky = ratio(dot(t, v), dot(f, v));
  } else {
    kx = ky = ratio(Math.hypot(t.x, t.y), Math.hypot(f.x, f.y));
  }
  return {
    ...start,
    sx: Math.max(MIN_SCALE, start.sx * kx),
    sy: Math.max(MIN_SCALE, start.sy * ky),
  };
}

/** dx/dy in screen px. */
export function nudge(
  l: Layer,
  dx: number,
  dy: number,
  view: ViewTransform,
): Layer {
  return { ...l, cx: l.cx + dx / view.scale, cy: l.cy + dy / view.scale };
}

/** Change the crop, keeping the visible content where it is on the background. */
export function setCrop(l: Layer, crop: Crop): Layer {
  const shift = {
    x: crop.x + crop.w / 2 - (l.crop.x + l.crop.w / 2),
    y: crop.y + crop.h / 2 - (l.crop.y + l.crop.h / 2),
  };
  const c = layerToBg(l, shift);
  return { ...l, crop, cx: c.x, cy: c.y };
}

/**
 * Make a layer the new background (spec: crop + flip bake into the background;
 * 1 bg px = 1 source px). Everything else is re-projected into the new frame.
 * Exact when the promoted layer has sx == sy; with stretch plus rotation the
 * re-projection of other layers is only approximate (a rotated stretch cannot
 * be expressed as scale-then-rotate in the new frame). If fitCanvasLimits
 * reduces the new background, layer positions are not rescaled to match.
 */
export function promoteToBackground(scene: Scene, layerId: string): Scene {
  const P = scene.layers.find((l) => l.id === layerId);
  if (!P) return scene;
  const { crop } = P;
  const lim = fitCanvasLimits(crop.w, crop.h);
  const background: Background = {
    id: P.id,
    label: P.label,
    srcW: P.srcW,
    srcH: P.srcH,
    crop: { ...crop },
    flipX: P.flipX,
    w: lim.w,
    h: lim.h,
    opacity: 1,
    visible: true,
  };

  const reproject = (L: Layer): Layer => {
    const loc = bgToLayer(P, { x: L.cx, y: L.cy }); // source px, flip undone
    return {
      ...L,
      cx: crop.w / 2 + (P.flipX ? -loc.x : loc.x),
      cy: crop.h / 2 + loc.y,
      sx: L.sx / P.sx,
      sy: L.sy / P.sy,
      // The new background keeps P's flip, so it looks exactly as P did; other
      // layers keep their own flip and only the centre's x is mirrored.
      rot: L.rot - P.rot,
    };
  };

  const old = scene.background;
  const oldAsLayer: Layer[] = old
    ? [
        {
          id: old.id,
          label: old.label,
          srcW: old.srcW,
          srcH: old.srcH,
          cx: old.w / 2,
          cy: old.h / 2,
          sx: old.w / old.crop.w,
          sy: old.h / old.crop.h,
          rot: 0,
          opacity: old.opacity,
          blend: "normal",
          crop: { ...old.crop },
          flipX: old.flipX,
          visible: old.visible,
        },
      ]
    : [];
  const layers = [...oldAsLayer, ...scene.layers.filter((l) => l.id !== layerId)];
  return { background, layers: layers.map(reproject) };
}

/** Degrees normalised to (−180, 180]; rotation itself is stored unbounded. */
export function normalizeDeg(deg: number): number {
  const r = deg - 360 * Math.ceil((deg - 180) / 360);
  return r === -180 ? 180 : r;
}

/** Scale from a width % or height % entry. With `locked`, the other axis
 *  follows so `ratio` (start sy / start sx) is kept. Never below MIN_SCALE. */
export function scaleFromPercent(
  axis: "x" | "y",
  percent: number,
  locked: boolean,
  current: { sx: number; sy: number },
  ratio: number,
): { sx: number; sy: number } {
  const v = Math.max(MIN_SCALE, percent / 100);
  if (!locked) return axis === "x" ? { sx: v, sy: current.sy } : { sx: current.sx, sy: v };
  return axis === "x"
    ? { sx: v, sy: Math.max(MIN_SCALE, v * ratio) }
    : { sx: Math.max(MIN_SCALE, v / ratio), sy: v };
}

/** "Reset transform": no rotation, and the size a new layer of the cropped
 *  image would get. The centre, crop and flip are kept. */
export function resetTransform(
  l: Layer,
  bg: Background | null,
): Pick<Layer, "rot" | "sx" | "sy"> {
  const { sx, sy } = initialPlacement(l.crop.w, l.crop.h, bg, { x: l.cx, y: l.cy });
  return { rot: 0, sx, sy };
}
