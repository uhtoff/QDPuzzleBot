/** Export of the overlay scene: size check, PNG render, copy and download. */
import { ApiError } from "../../api";
import { drawScene, exportView } from "./draw";
import { exportBounds, fitCanvasLimits, layerBounds, MAX_AREA, MAX_SIDE } from "./geometry";
import type { Bounds, Scene } from "./types";

export type ExportCheck =
  | { ok: true; bounds: Bounds; scale: number }
  | { ok: false; message: string };

/** How far a rect extends beyond the background rect (or the origin), any side. */
function overhang(b: Bounds, w: number, h: number): number {
  return Math.max(-b.x, -b.y, b.x + b.w - w, b.y + b.h - h, 0);
}

/** The largest export scale: a layer shrunk below 1/4 loses some detail. */
export const EXPORT_SCALE_MAX = 4;
/** Bisection steps for exportScale's rounding fix: (4 − 1) / 2^50 is far below a pixel. */
const EXPORT_SCALE_BISECT_STEPS = 50;

/**
 * Output px per background px for an export of `bounds`: enough that the
 * most-shrunk visible layer keeps one output px per source px (1 / its
 * smaller scale), capped at EXPORT_SCALE_MAX, then reduced until the scaled
 * bounds fit the canvas limits. Never below 1 (exportCheck refuses what does
 * not fit even then).
 */
export function exportScale(scene: Scene, bounds: Bounds): number {
  let s = 1;
  for (const l of scene.layers) if (l.visible) s = Math.max(s, 1 / Math.min(l.sx, l.sy));
  s = Math.min(s, EXPORT_SCALE_MAX, MAX_SIDE / bounds.w, MAX_SIDE / bounds.h, Math.sqrt(MAX_AREA / (bounds.w * bounds.h)));
  // Rounding the canvas up to whole pixels can tip that fit over a limit.
  // The rounded size only grows with s, so bisect for the largest s that fits
  // (s = 1 always does: exportCheck refuses before asking otherwise).
  const fits = (k: number) => !fitCanvasLimits(Math.ceil(bounds.w * k), Math.ceil(bounds.h * k)).reduced;
  if (s > 1 && !fits(s)) {
    let lo = 1;
    let hi = s;
    for (let i = 0; i < EXPORT_SCALE_BISECT_STEPS; i++) {
      const mid = (lo + hi) / 2;
      if (fits(mid)) lo = mid;
      else hi = mid;
    }
    s = lo;
  }
  return Math.max(1, s);
}

export function exportCheck(scene: Scene): ExportCheck {
  const bounds = exportBounds(scene);
  if (bounds.w <= 0 || bounds.h <= 0) {
    return { ok: false, message: "Nothing to save" };
  }
  if (
    bounds.w <= MAX_SIDE &&
    bounds.h <= MAX_SIDE &&
    bounds.w * bounds.h <= MAX_AREA
  ) {
    return { ok: true, bounds, scale: exportScale(scene, bounds) };
  }
  const bg = scene.background;
  const bgW = bg ? bg.w : 0;
  const bgH = bg ? bg.h : 0;
  const names = scene.layers
    .filter((l) => l.visible)
    .map((l) => ({ label: l.label, d: overhang(layerBounds(l), bgW, bgH) }))
    .filter((x) => x.d > 0)
    .sort((a, b) => b.d - a.d)
    .slice(0, 3)
    .map((x) => x.label);
  return {
    ok: false,
    message: `Too large to save (${bounds.w}×${bounds.h}). Move or hide: ${names.join(", ")}`,
  };
}

/** Render `bounds` at `scale` output px per background px (see exportScale). */
export function renderExport(
  scene: Scene,
  images: Map<string, CanvasImageSource>,
  bounds: Bounds,
  scale: number,
): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = Math.ceil(bounds.w * scale);
  canvas.height = Math.ceil(bounds.h * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return Promise.reject(new Error("No 2D canvas context"));
  if ("imageSmoothingQuality" in ctx) ctx.imageSmoothingQuality = "high";
  drawScene(ctx, scene, images, exportView(bounds, scale), {
    w: canvas.width,
    h: canvas.height,
  });
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(new Error("PNG encoding failed"))),
      "image/png",
    ),
  );
}

/** Put a PNG on the clipboard; never throws. `png` may still be rendering:
 *  call this synchronously in the user's gesture (Safari drops the gesture
 *  across an await), and the clipboard waits for the promise. */
export async function copyPng(png: Blob | Promise<Blob>): Promise<"copied" | "unsupported"> {
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
    return "copied";
  } catch {
    return "unsupported"; // incl. ClipboardItem undefined (ReferenceError)
  }
}

const DOWNLOAD_URL_LIFETIME_MS = 10_000;

export function downloadPng(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Not at once: the download may not have read the blob yet, and Download
  // is the way out when Copy and Save fail.
  setTimeout(() => URL.revokeObjectURL(url), DOWNLOAD_URL_LIFETIME_MS);
}

const mb = (n: number) => Math.round(n / (1024 * 1024));

/**
 * Upload the export at `scale`, sized against the server's upload cap first.
 * A sharp export has up to 16× the pixels, so it can pass where the plain one
 * fits: when the sharp PNG is over `maxBytes` it is dropped unsent and 1× is
 * rendered instead (the server answers an oversized body with a proxy 502, not
 * a clean 413, so the check has to happen here). When the cap is unknown
 * (`null`), or a refusal still comes back as 413/too_large, one retry at 1×.
 * Resolves with the scale that went up; rejects with the last failure.
 */
export async function uploadSharpest<T>(
  scale: number,
  render: (scale: number) => Promise<Blob>,
  upload: (png: Blob) => Promise<T>,
  maxBytes: number | null,
): Promise<{ result: T; scale: number }> {
  let png = await render(scale);
  let used = scale;
  if (maxBytes != null && png.size > maxBytes && scale > 1) {
    png = await render(1);
    used = 1;
  }
  if (maxBytes != null && png.size > maxBytes) {
    throw new Error(`Too large to save (${mb(png.size)} MB; the limit is ${mb(maxBytes)} MB)`);
  }
  try {
    return { result: await upload(png), scale: used };
  } catch (err) {
    // Only a size refusal: a bare 413 (the body-size guard) or the upload
    // route's too_large slug. Anything else would fail at 1× too.
    const tooLarge = err instanceof ApiError && (err.status === 413 || err.slug === "too_large");
    if (used <= 1 || !tooLarge) throw err;
    return { result: await upload(await render(1)), scale: 1 };
  }
}
