/** Crop-mode geometry. In crop mode the selected layer is shown unrotated, at
 *  its own scale and flip, with its applied crop's centre still at (cx, cy);
 *  the crop rect is edited in the image's source pixels. No DOM. */
import type { ViewTransform } from "../canvasMath";
import { bgToLayer, HANDLE_PX, layerToBg } from "./geometry";
import type { Crop, Handle, Layer, Point, Scene } from "./types";

export type CropHandle = Exclude<Handle, "rotate">;
type EdgeHandle = Exclude<CropHandle, "body">;

const unrotated = (l: Layer): Layer => ({ ...l, rot: 0 });
const cropCentre = (c: Crop): Point => ({ x: c.x + c.w / 2, y: c.y + c.h / 2 });

/** Source px of the layer's image → background px, in the crop-mode frame. */
export function cropSourceToBg(l: Layer, p: Point): Point {
  const c = cropCentre(l.crop);
  return layerToBg(unrotated(l), { x: p.x - c.x, y: p.y - c.y });
}

/** Exact inverse of cropSourceToBg. */
export function bgToCropSource(l: Layer, p: Point): Point {
  const c = cropCentre(l.crop);
  const q = bgToLayer(unrotated(l), p);
  return { x: q.x + c.x, y: q.y + c.y };
}

export const fullCrop = (l: Pick<Layer, "srcW" | "srcH">): Crop => ({ x: 0, y: 0, w: l.srcW, h: l.srcH });

export const isFullCrop = (l: Pick<Layer, "srcW" | "srcH">, c: Crop): boolean =>
  c.x === 0 && c.y === 0 && c.w === l.srcW && c.h === l.srcH;

const EDGE_LOCAL: Record<EdgeHandle, [number, number]> = {
  nw: [0, 0], n: [0.5, 0], ne: [1, 0], e: [1, 0.5],
  se: [1, 1], s: [0.5, 1], sw: [0, 1], w: [0, 0.5],
};

/** Handle positions of `rect` (source px) in screen px. Names are source
 *  edges: with flipX, "w" (the image's left edge) is drawn on the right. */
export function cropHandlePoints(l: Layer, rect: Crop, view: ViewTransform): Record<EdgeHandle, Point> {
  const out = {} as Record<EdgeHandle, Point>;
  for (const [h, [kx, ky]] of Object.entries(EDGE_LOCAL) as [EdgeHandle, [number, number]][]) {
    const b = cropSourceToBg(l, { x: rect.x + kx * rect.w, y: rect.y + ky * rect.h });
    out[h] = { x: b.x * view.scale + view.offset.x, y: b.y * view.scale + view.offset.y };
  }
  return out;
}

/** Corners first, then sides; else "body" inside the rect; else null. */
export function cropHandleAt(l: Layer, rect: Crop, view: ViewTransform, screen: Point): CropHandle | null {
  const hp = cropHandlePoints(l, rect, view);
  const order: EdgeHandle[] = ["nw", "ne", "se", "sw", "n", "e", "s", "w"];
  for (const h of order) {
    if (Math.hypot(screen.x - hp[h].x, screen.y - hp[h].y) <= HANDLE_PX) return h;
  }
  const p = bgToCropSource(l, {
    x: (screen.x - view.offset.x) / view.scale,
    y: (screen.y - view.offset.y) / view.scale,
  });
  const inside = p.x >= rect.x && p.x <= rect.x + rect.w && p.y >= rect.y && p.y <= rect.y + rect.h;
  return inside ? "body" : null;
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Drag `handle` of `start` from `from` to `to` (both source px). Edges move by
 *  the drag, rounded to whole px, kept inside the image and at least 1 px
 *  wide/high; "body" moves the whole rect, kept inside the image. */
export function dragCrop(
  start: Crop,
  handle: CropHandle,
  from: Point,
  to: Point,
  srcW: number,
  srcH: number,
): Crop {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  let x0 = start.x;
  let y0 = start.y;
  let x1 = start.x + start.w;
  let y1 = start.y + start.h;
  if (handle === "body") {
    const mx = clamp(Math.round(dx), -x0, srcW - x1);
    const my = clamp(Math.round(dy), -y0, srcH - y1);
    return { x: x0 + mx, y: y0 + my, w: start.w, h: start.h };
  }
  if (handle.includes("w")) x0 = clamp(Math.round(x0 + dx), 0, x1 - 1);
  if (handle.includes("e")) x1 = clamp(Math.round(x1 + dx), x0 + 1, srcW);
  if (handle.includes("n")) y0 = clamp(Math.round(y0 + dy), 0, y1 - 1);
  if (handle.includes("s")) y1 = clamp(Math.round(y1 + dy), y0 + 1, srcH);
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/** The scene for the scene canvas: in crop mode the layer being cropped is
 *  left out, because the chrome draws it unrotated for cropping. */
export function sceneForCanvas(scene: Scene, selectedId: string | null, cropMode: boolean): Scene {
  if (!cropMode || !scene.layers.some((l) => l.id === selectedId)) return scene;
  return { ...scene, layers: scene.layers.map((l) => (l.id === selectedId ? { ...l, visible: false } : l)) };
}
