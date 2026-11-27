import { bgToLayer } from "./geometry";
import type { Layer, Point } from "./types";

/** Minimum alpha (0–255) for a pixel to count as a hit. */
export const ALPHA_HIT = 16;

/**
 * Topmost visible layer (layers are bottom → top) whose cropped rect contains
 * `p` and whose pixel there is at least ALPHA_HIT. `alphaAt` samples the
 * layer's source image at (srcX, srcY) in unflipped source pixels.
 */
export function pickLayer(
  layers: Layer[],
  p: Point,
  alphaAt: (id: string, srcX: number, srcY: number) => number,
): string | null {
  for (let i = layers.length - 1; i >= 0; i--) {
    const l = layers[i];
    if (!l.visible) continue;
    // bgToLayer already undoes the flip, so local is in unflipped source orientation.
    const local = bgToLayer(l, p);
    const hw = l.crop.w / 2;
    const hh = l.crop.h / 2;
    if (Math.abs(local.x) > hw || Math.abs(local.y) > hh) continue;
    const srcX = l.crop.x + hw + local.x;
    const srcY = l.crop.y + hh + local.y;
    if (alphaAt(l.id, srcX, srcY) >= ALPHA_HIT) return l.id;
  }
  return null;
}
