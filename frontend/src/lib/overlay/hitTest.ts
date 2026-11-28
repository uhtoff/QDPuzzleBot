import { bgToLayer } from "./geometry";
import type { Layer, Point } from "./types";

/** Whether `p` (background px) is inside the layer's rotated, cropped box, edges included. */
function boxContains(l: Layer, p: Point): boolean {
  const local = bgToLayer(l, p);
  return Math.abs(local.x) <= l.crop.w / 2 && Math.abs(local.y) <= l.crop.h / 2;
}

/**
 * The layer a click at `p` selects. Candidates are the visible layers whose
 * box contains `p`, top → bottom (layers are stored bottom → top); the pixels
 * themselves do not matter, so a sticker's transparent middle still counts.
 * Without `after`, or when `after` is not a candidate, the topmost; with it,
 * the candidate below `after`, wrapping back to the topmost — so clicking
 * again on one spot walks down through everything under it.
 */
export function pickLayer(layers: Layer[], p: Point, opts: { after?: string | null }): string | null {
  const hits: string[] = [];
  for (let i = layers.length - 1; i >= 0; i--) {
    const l = layers[i];
    if (l.visible && boxContains(l, p)) hits.push(l.id);
  }
  if (hits.length === 0) return null;
  const at = opts.after == null ? -1 : hits.indexOf(opts.after);
  return at < 0 ? hits[0] : hits[(at + 1) % hits.length];
}
