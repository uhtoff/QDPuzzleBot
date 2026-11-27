/** Export of the overlay scene: size check, PNG render, copy and download. */
import { drawScene, exportView } from "./draw";
import { exportBounds, layerBounds, MAX_AREA, MAX_SIDE } from "./geometry";
import type { Bounds, Scene } from "./types";

export type ExportCheck =
  | { ok: true; bounds: Bounds }
  | { ok: false; message: string };

/** How far a rect extends beyond the background rect (or the origin), any side. */
function overhang(b: Bounds, w: number, h: number): number {
  return Math.max(-b.x, -b.y, b.x + b.w - w, b.y + b.h - h, 0);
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
    return { ok: true, bounds };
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

export function renderExport(
  scene: Scene,
  images: Map<string, CanvasImageSource>,
  bounds: Bounds,
): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = bounds.w;
  canvas.height = bounds.h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return Promise.reject(new Error("No 2D canvas context"));
  drawScene(ctx, scene, images, exportView(bounds), {
    w: bounds.w,
    h: bounds.h,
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
