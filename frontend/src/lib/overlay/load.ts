/** Loading images into the overlay editor: source preparation (mark-up
 *  flatten, canvas-limit reduction), alpha maps for click-through picking, and
 *  a context wrapper for drawing at devicePixelRatio. The pure parts at the
 *  top are unit-tested; the DOM parts at the bottom are not. */
import type { MediaMark } from "../../types";
import { flattenMarkup } from "../markupSnapshot";
import { fitCanvasLimits } from "./geometry";

/** Longest side of an alpha map; picking needs only coarse resolution. */
export const ALPHA_MAP_MAX = 1024;

/** A downsampled alpha channel of a source image of size srcW × srcH. */
export type AlphaMap = { w: number; h: number; srcW: number; srcH: number; data: Uint8Array };

/** Map size for a source: longest side at most `max`, never enlarged, ≥ 1. */
export function alphaMapSize(srcW: number, srcH: number, max = ALPHA_MAP_MAX): { w: number; h: number } {
  const k = Math.min(1, max / Math.max(srcW, srcH));
  return { w: Math.max(1, Math.round(srcW * k)), h: Math.max(1, Math.round(srcH * k)) };
}

/** The alpha bytes of an RGBA buffer (as from getImageData). */
export function alphaFromRgba(rgba: ArrayLike<number>, w: number, h: number): Uint8Array {
  const out = new Uint8Array(w * h);
  for (let i = 0; i < out.length; i++) out[i] = rgba[i * 4 + 3];
  return out;
}

/** Alpha (0–255) at unflipped source pixel (x, y), sampled proportionally.
 *  0 outside [0, srcW) × [0, srcH): pickLayer's containment is inclusive at
 *  the far edge, so x === srcW must not read a pixel. */
export function sampleAlpha(map: AlphaMap, x: number, y: number): number {
  if (!(x >= 0 && y >= 0 && x < map.srcW && y < map.srcH)) return 0;
  const mx = Math.min(map.w - 1, Math.floor((x / map.srcW) * map.w));
  const my = Math.min(map.h - 1, Math.floor((y / map.srcH) * map.h));
  return map.data[my * map.w + mx];
}

/**
 * A view of `ctx` whose setTransform is pre-multiplied by `k`, so drawing code
 * written in CSS pixels lands on a canvas backed at k device pixels per CSS
 * pixel. Everything else passes straight through to the real context. The
 * draw module resets the transform itself (setTransform), so scaling the
 * context once up front would be undone; this keeps handle sizes and the
 * rotate-handle offset in the same CSS pixels that handleAt hit-tests in.
 */
export function scaledCtx<C extends object>(ctx: C, k: number): C {
  return new Proxy(ctx, {
    get(target, prop) {
      if (prop === "setTransform") {
        return (a: number, b: number, c: number, d: number, e: number, f: number) =>
          (target as unknown as CanvasRenderingContext2D).setTransform(a * k, b * k, c * k, d * k, e * k, f * k);
      }
      const v: unknown = Reflect.get(target, prop);
      return typeof v === "function" ? v.bind(target) : v;
    },
    set(target, prop, value) {
      return Reflect.set(target, prop, value);
    },
  });
}

/** CSS cursor for a handle; `angle` is the handle's direction from the
 *  layer's centre on screen, in degrees, so rotated layers get the right
 *  resize arrows. */
export function cursorFor(handle: string | null, angle: number): string {
  if (handle === null) return "default";
  if (handle === "body") return "move";
  if (handle === "rotate") return "grab";
  const a = ((angle % 180) + 180) % 180; // direction is unsigned
  const bucket = Math.round(a / 45) % 4;
  return ["ew-resize", "nwse-resize", "ns-resize", "nesw-resize"][bucket];
}

/** Marks the editor's canvas area; keys there are always the editor's. */
export const CANVAS_ATTR = "data-overlay-canvas";
/** Marks containers of the editor's own controls (sidebar, toolbar). */
export const CONTROLS_ATTR = "data-overlay-controls";

const CONTROL_SELECTOR = [
  "button", "select", "a[href]",
  "[role=button]", "[role=slider]", "[role=checkbox]", "[role=radio]", "[role=switch]",
  "[role=tab]", "[role=option]", "[role=menuitem]", `[${CONTROLS_ATTR}]`,
].join(",");

/** The parts of an Element that keyScope reads, so it can be tested without a DOM. */
export type KeyTargetLike = {
  tagName?: string;
  isContentEditable?: boolean;
  closest?: (selector: string) => { contains?: (other: unknown) => boolean } | null;
};

/**
 * Where a key event's target sits, for deciding which editor shortcuts apply:
 * - "canvas": the canvas area, or nothing focused (body) — every shortcut;
 * - "page": some other non-control element of the editor's dialog — every
 *   shortcut except Tab, which keeps moving focus;
 * - "control": a focused button, slider, checkbox, list handle… — the control
 *   keeps its keys, except undo / redo / copy and Esc (see controlKeyAction);
 * - "text": a text field — nothing;
 * - "elsewhere": inside a different dialog (e.g. a confirm on top) — nothing.
 */
export type KeyScope = "canvas" | "page" | "control" | "text" | "elsewhere";

export function keyScope(target: KeyTargetLike | null, editorRoot: unknown): KeyScope {
  const tag = typeof target?.tagName === "string" ? target.tagName.toLowerCase() : null;
  if (!target || tag === null || tag === "body" || tag === "html") return "canvas";
  const closest = (sel: string) => (target.closest ? target.closest(sel) : null);
  if (closest(`[${CANVAS_ATTR}]`)) return "canvas";
  const dialog = closest("[role=dialog]");
  if (dialog && editorRoot && dialog.contains && !dialog.contains(editorRoot)) return "elsewhere";
  if (tag === "input" || tag === "textarea" || target.isContentEditable) return "text";
  if (closest(CONTROL_SELECTOR)) return "control";
  return "page";
}

/** The parts of a KeyboardEvent the shortcut rules read. */
export type KeyLike = { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey: boolean };

/** Ctrl/⌘ shortcuts: Z undo, Shift+Z / Y redo, C copy. Null for any other
 *  key, without Ctrl/⌘, or with Alt. */
export function modifierAction(e: KeyLike): "undo" | "redo" | "copy" | null {
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return null;
  const k = e.key.toLowerCase();
  if (k === "z") return e.shiftKey ? "redo" : "undo";
  if (k === "y" && !e.shiftKey) return "redo";
  if (k === "c" && !e.shiftKey) return "copy";
  return null;
}

/**
 * The editor's action for a key in "control" scope (a focused button,
 * slider, radio…), or null to leave the key to the control. The control
 * keeps its own keys (slider arrows, Space on a button, list handles), but
 * none of them uses undo / redo / copy, so those stay the editor's; Esc
 * cancels crop mode, else clears the selection, else (null) falls through
 * to the modal. Text fields are "text" scope and never get here, so native
 * text undo and copy are untouched.
 */
export function controlKeyAction(
  e: KeyLike,
  s: { cropMode: boolean; selectedId: string | null },
): "undo" | "redo" | "copy" | "cancelCrop" | "deselect" | null {
  const mod = modifierAction(e);
  if (mod) return mod;
  if (e.key !== "Escape" || e.ctrlKey || e.metaKey || e.altKey) return null;
  if (s.cropMode) return "cancelCrop";
  if (s.selectedId) return "deselect";
  return null;
}

// ---- DOM ----

export type LoadedSource = {
  source: CanvasImageSource;
  w: number;
  h: number;
  /** True when the source was scaled down to fit the canvas limits. */
  reduced: boolean;
};

function makeCanvas(w: number, h: number): { canvas: HTMLCanvasElement; ctx: CanvasRenderingContext2D } {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas isn't available in this browser.");
  return { canvas, ctx };
}

/** Fetch a same-origin URL as a blob. */
export async function fetchBlob(url: string): Promise<Blob> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`Couldn't load image (${r.status})`);
  return r.blob();
}

/**
 * Decode an image and prepare the source the editor stores. With mark-up it
 * is flattened first (the snapshot grows to take in margin mark-up); a source
 * over the canvas limits is reduced, and either reduction is reported.
 */
export async function loadSource(
  blob: Blob,
  marks: MediaMark[] | undefined,
): Promise<LoadedSource> {
  const bitmap = await createImageBitmap(blob);
  if (marks && marks.length > 0) {
    let k = 1;
    const canvas = flattenMarkup(bitmap, marks, bitmap.width, bitmap.height, {
      fontFamily: getComputedStyle(document.body).fontFamily,
      scaleFor: (w, h) => (k = fitCanvasLimits(w, h).w / w),
    });
    bitmap.close();
    return { source: canvas, w: canvas.width, h: canvas.height, reduced: k < 1 };
  }
  const lim = fitCanvasLimits(bitmap.width, bitmap.height);
  if (!lim.reduced) return { source: bitmap, w: bitmap.width, h: bitmap.height, reduced: false };
  const { canvas, ctx } = makeCanvas(lim.w, lim.h);
  ctx.drawImage(bitmap, 0, 0, lim.w, lim.h);
  bitmap.close();
  return { source: canvas, w: lim.w, h: lim.h, reduced: true };
}

/** Build the alpha map for a stored source of size srcW × srcH. */
export function buildAlphaMap(source: CanvasImageSource, srcW: number, srcH: number): AlphaMap {
  const { w, h } = alphaMapSize(srcW, srcH);
  const { ctx } = makeCanvas(w, h);
  ctx.drawImage(source, 0, 0, w, h);
  const data = alphaFromRgba(ctx.getImageData(0, 0, w, h).data, w, h);
  return { w, h, srcW, srcH, data };
}

/** Two-tone checkerboard pattern for the underlay. */
export function checkerPattern(ctx: CanvasRenderingContext2D): CanvasPattern | string {
  const { canvas, ctx: t } = makeCanvas(16, 16);
  t.fillStyle = "#ffffff";
  t.fillRect(0, 0, 16, 16);
  t.fillStyle = "#d9d9d9";
  t.fillRect(0, 0, 8, 8);
  t.fillRect(8, 8, 8, 8);
  return ctx.createPattern(canvas, "repeat") ?? "#ffffff";
}
