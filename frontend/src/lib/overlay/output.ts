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

export type ExportFormat = "png" | "jpeg";
/** Photos as PNG are huge; at this quality a JPEG keeps text legible. */
export const JPEG_QUALITY = 0.92;

/** Render `bounds` at `scale` output px per background px (see exportScale).
 *  "jpeg" has no transparency, so empty areas come out white, not black. */
export function renderExport(
  scene: Scene,
  images: Map<string, CanvasImageSource>,
  bounds: Bounds,
  scale: number,
  format: ExportFormat = "png",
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
  if (format === "jpeg") {
    // Behind what is drawn (drawScene clears first, so a fill before it would
    // be wiped): white wherever the canvas is still transparent.
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "destination-over";
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  const mime = format === "jpeg" ? "image/jpeg" : "image/png";
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(new Error(`${format.toUpperCase()} encoding failed`))),
      mime,
      format === "jpeg" ? JPEG_QUALITY : undefined,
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
const MAX_STEP_DOWNS = 3;

/**
 * Upload the export at `scale`, keeping the text as sharp as the server's
 * upload cap `maxBytes` allows. The server answers an oversized body with a
 * proxy 502, not a clean 413, so the size is checked here and nothing over
 * the cap is ever sent. Ladder: PNG at `scale`; else JPEG at `scale`; else
 * JPEG at up to three smaller scales sized from the last attempt; else a
 * "Too large" error. With `maxBytes` null (cap unknown) it uploads the PNG
 * and, on a 413/too_large refusal, retries once at 1×.
 * Resolves with the scale and format that went up.
 */
export async function uploadSharpest<T>(
  scale: number,
  render: (scale: number, format: ExportFormat) => Promise<Blob>,
  upload: (blob: Blob, format: ExportFormat) => Promise<T>,
  maxBytes: number | null,
): Promise<{ result: T; scale: number; format: ExportFormat }> {
  if (maxBytes == null) {
    try {
      return { result: await upload(await render(scale, "png"), "png"), scale, format: "png" };
    } catch (err) {
      // Only a size refusal: a bare 413 (the body-size guard) or the upload
      // route's too_large slug. Anything else would fail at 1× too.
      const tooLarge = err instanceof ApiError && (err.status === 413 || err.slug === "too_large");
      if (scale <= 1 || !tooLarge) throw err;
      return { result: await upload(await render(1, "png"), "png"), scale: 1, format: "png" };
    }
  }
  let blob = await render(scale, "png");
  let used = scale;
  let format: ExportFormat = "png";
  if (blob.size > maxBytes) {
    format = "jpeg";
    blob = await render(scale, "jpeg");
    for (let i = 0; i < MAX_STEP_DOWNS && blob.size > maxBytes && used > 1; i++) {
      const next = Math.max(1, used * Math.sqrt((maxBytes * 0.9) / blob.size));
      used = next < used ? next : 1;
      blob = await render(used, "jpeg");
    }
  }
  if (blob.size > maxBytes) {
    throw new Error(`Too large to save (${mb(blob.size)} MB; the limit is ${mb(maxBytes)} MB)`);
  }
  return { result: await upload(blob, format), scale: used, format };
}
