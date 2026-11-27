/** Pure geometry for the image-overlay tool. No DOM. */
import type { ViewTransform } from "../canvasMath";
import type { Background, Bounds, Layer, Point, Scene } from "./types";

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

/** Fit the background plus FRAME on each side into the viewport, centred. */
export function fitView(
  bg: Background,
  frameW: number,
  frameH: number,
): ViewTransform {
  const totalW = bg.w * (1 + 2 * FRAME);
  const totalH = bg.h * (1 + 2 * FRAME);
  const scale = Math.min(frameW / totalW, frameH / totalH);
  return {
    scale,
    offset: {
      x: frameW / 2 - (bg.w / 2) * scale,
      y: frameH / 2 - (bg.h / 2) * scale,
    },
  };
}
