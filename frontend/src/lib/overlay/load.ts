/** Loading images into the overlay editor and wiring its input: source
 *  preparation (mark-up flatten, canvas-limit reduction), a context wrapper
 *  for drawing at devicePixelRatio, click and key rules. The pure parts at the
 *  top are unit-tested; the DOM parts at the bottom are not. */
import type { MediaMark } from "../../types";
import type { Point } from "../canvasMath";
import { flattenMarkup } from "../markupSnapshot";
import { fitCanvasLimits } from "./geometry";

/** How far (screen px) a press may wander and still be a click. */
export const CLICK_SLOP = 3;

/** Whether the pointer at `p` has moved beyond CLICK_SLOP from where it went down. */
export function movedPastSlop(down: Point, p: Point): boolean {
  return Math.hypot(p.x - down.x, p.y - down.y) > CLICK_SLOP;
}

/**
 * Classify a release. `moved`: the press went past CLICK_SLOP at some point
 * (a drag), which breaks the click chain. Otherwise it is a click, and a
 * "repeat" when the previous click ended within CLICK_SLOP of this one, with
 * no drag between. `last` is the chain to pass to the next release.
 */
export function releaseClick(
  last: Point | null,
  up: Point,
  moved: boolean,
): { kind: "drag" | "click" | "repeat"; last: Point | null } {
  if (moved) return { kind: "drag", last: null };
  const repeat = last !== null && !movedPastSlop(last, up);
  return { kind: repeat ? "repeat" : "click", last: up };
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

/** Elements that take keys of their own. */
const INTERACTIVE = [
  "button", "select", "a[href]",
  "[role=button]", "[role=slider]", "[role=checkbox]", "[role=radio]", "[role=switch]",
  "[role=tab]", "[role=option]", "[role=menuitem]",
];
/** Input types nobody types into: they are controls (a SegmentedControl's
 *  options are real radio inputs), so they keep undo / redo / copy and Esc. */
const UNTYPED_INPUTS = new Set(["radio", "checkbox", "range", "button", "submit", "reset", "color", "file"]);
const CONTROL_SELECTOR = [...INTERACTIVE, `[${CONTROLS_ATTR}]`].join(",");
const INTERACTIVE_SELECTOR = INTERACTIVE.join(",");

/** The parts of an Element that keyScope reads, so it can be tested without a DOM. */
export type KeyTargetLike = {
  tagName?: string;
  type?: string;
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
  if (tag === "input" && UNTYPED_INPUTS.has(target.type ?? "")) return "control";
  if (tag === "input" || tag === "textarea" || target.isContentEditable) return "text";
  if (closest(CONTROL_SELECTOR)) return "control";
  return "page";
}

/**
 * Whether focus sits on a plain element of the editor's controls — such as
 * the sidebar's scroll box, which a click on a layer row (not itself a focus
 * stop) leaves focused. keyScope counts that as "control", so the layer keys
 * would stop working; the editor hands focus back to the canvas instead.
 * False for a real control or text field, which keep their own keys.
 */
export function strayControlsFocus(active: KeyTargetLike | null): boolean {
  if (!active?.closest || typeof active.tagName !== "string") return false;
  const tag = active.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || active.isContentEditable) return false;
  return active.closest(`[${CONTROLS_ATTR}]`) !== null && active.closest(INTERACTIVE_SELECTOR) === null;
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

/** The distinct media ids of the pieces among `marks`, in first-seen order. */
export function pieceMediaIds(marks: MediaMark[]): number[] {
  return [...new Set(marks.filter((m) => m.kind === "piece" && m.shape.media != null).map((m) => m.shape.media as number))];
}

/** Load each distinct piece source once, in parallel, with `loadOne`. A source
 *  that fails to load is left out of the map (its piece is then not drawn)
 *  rather than failing the whole flatten. The caller releases the sources. */
export async function loadPiecesWith(
  marks: MediaMark[],
  loadOne: (id: number) => Promise<CanvasImageSource>,
): Promise<Map<number, CanvasImageSource>> {
  const out = new Map<number, CanvasImageSource>();
  await Promise.all(pieceMediaIds(marks).map(async (id) => {
    try {
      out.set(id, await loadOne(id));
    } catch { /* skipped: the piece is left out */ }
  }));
  return out;
}

/** The width each piece's source needs, by media id: the widest any of its
 *  pieces is drawn (`w` is a fraction of the board), at `scale` times the
 *  board's width, rounded up (at least 1). */
export function pieceDecodeWidths(marks: MediaMark[], boardW: number, scale: number): Map<number, number> {
  const out = new Map<number, number>();
  for (const m of marks) {
    if (m.kind !== "piece" || m.shape.media == null) continue;
    const need = Math.max(1, Math.ceil((m.shape.w ?? 0) * boardW * scale));
    out.set(m.shape.media, Math.max(out.get(m.shape.media) ?? 0, need));
  }
  return out;
}

/** A PNG, JPEG or WebP's stored width from the head of its bytes, or null when
 *  it can't be read (then the caller decodes at natural size). A JPEG's
 *  orientation tag is not applied: a turned photo's stored width is its
 *  displayed height, which only makes a decode slightly larger than needed. */
export function sniffImageWidth(b: Uint8Array): number | null {
  const u16 = (i: number) => (b[i] << 8) | b[i + 1];
  const u32 = (i: number) => ((b[i] << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3]) >>> 0;
  const ascii = (i: number, t: string) => [...t].every((c, k) => b[i + k] === c.charCodeAt(0));
  if (b.length >= 24 && b[0] === 0x89 && ascii(1, "PNG")) return u32(16);
  if (b.length >= 4 && b[0] === 0xff && b[1] === 0xd8) {
    let i = 2;
    while (i + 9 < b.length) {
      if (b[i] !== 0xff) { i++; continue; }
      const mk = b[i + 1];
      if (mk === 0xff) { i++; continue; }
      if (mk >= 0xc0 && mk <= 0xcf && mk !== 0xc4 && mk !== 0xc8 && mk !== 0xcc) return u16(i + 7);
      i += 2 + u16(i + 2);
    }
    return null;
  }
  if (b.length >= 30 && ascii(0, "RIFF") && ascii(8, "WEBP")) {
    if (ascii(12, "VP8X")) return 1 + (b[24] | (b[25] << 8) | (b[26] << 16));
    if (ascii(12, "VP8L")) return 1 + (((b[22] << 8) | b[21]) & 0x3fff);
    if (ascii(12, "VP8 ")) return ((b[27] << 8) | b[26]) & 0x3fff;
  }
  return null;
}

/** Decode `blob` no wider than `width` (never upscaled). Falls back to a
 *  natural-size decode when its width can't be read from the head. */
async function decodeAtMost(blob: Blob, width: number): Promise<ImageBitmap> {
  const natural = sniffImageWidth(new Uint8Array(await blob.slice(0, 262144).arrayBuffer()));
  if (natural == null || width >= natural) return createImageBitmap(blob);
  return createImageBitmap(blob, { resizeWidth: width, resizeQuality: "high" });
}

/** Decode each piece's source (without its own mark-up) from the media API, at
 *  the size it is drawn on a board `boardW` wide, flattened at `scale`. */
export function loadPieceSources(marks: MediaMark[], boardW: number, scale = 1): Promise<Map<number, CanvasImageSource>> {
  const widths = pieceDecodeWidths(marks, boardW, scale);
  return loadPiecesWith(marks, async (id) => decodeAtMost(await fetchBlob(`/api/media/${id}`), widths.get(id) ?? 1));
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
    const pieces = await loadPieceSources(marks, bitmap.width);
    let canvas: HTMLCanvasElement;
    try {
      canvas = flattenMarkup(bitmap, marks, bitmap.width, bitmap.height, {
        fontFamily: getComputedStyle(document.body).fontFamily,
        scaleFor: (w, h) => (k = fitCanvasLimits(w, h).w / w),
        pieces,
      });
    } finally {
      for (const src of pieces.values()) releaseSource(src);
      bitmap.close();
    }
    return { source: canvas, w: canvas.width, h: canvas.height, reduced: k < 1 };
  }
  const lim = fitCanvasLimits(bitmap.width, bitmap.height);
  if (!lim.reduced) return { source: bitmap, w: bitmap.width, h: bitmap.height, reduced: false };
  const { canvas, ctx } = makeCanvas(lim.w, lim.h);
  ctx.drawImage(bitmap, 0, 0, lim.w, lim.h);
  bitmap.close();
  return { source: canvas, w: lim.w, h: lim.h, reduced: true };
}

/** Free a stored source's pixels now rather than at the next garbage
 *  collection: a decoded background near the canvas limit is ~400 MB. A
 *  bitmap is closed; a canvas (a reduced or flattened image) is emptied. */
export function releaseSource(source: CanvasImageSource): void {
  const s = source as { close?: () => void; width?: number; height?: number };
  if (typeof s.close === "function") s.close();
  else {
    s.width = 0;
    s.height = 0;
  }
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
