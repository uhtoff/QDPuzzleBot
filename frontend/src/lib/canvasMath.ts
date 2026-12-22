/** Pure coordinate maths for the canvas viewer and the markup overlay.
 *
 * Extracted from CanvasView/MarkupCanvas so it can be tested without a DOM.
 * Nothing here reads the document: callers pass in the rect they measured and
 * keep every getBoundingClientRect/ref where it was.
 */

import type { MediaMark } from "../types";
import { pieceLocal, piecesUnder } from "./pieces";

/** Zoom limits. Below 0.02 a big sheet is a smudge; above 4 the tiles are
 *  being upscaled past their own resolution. */
export const MIN_SCALE = 0.02;
export const MAX_SCALE = 4;

export type Point = { x: number; y: number };
export type ViewTransform = { scale: number; offset: Point };
export type Rect = { left: number; top: number; width: number; height: number };

export function clampScale(scale: number): number {
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, scale));
}

/** Zoom about an arbitrary anchor (in wrapper-local pixels), keeping whatever
 *  is under the anchor fixed on screen. The button controls anchor on the
 *  viewport centre; wheel and pinch anchor on the cursor/fingers. */
export function zoomAt(
  { scale, offset }: ViewTransform,
  factor: number,
  anchorX: number,
  anchorY: number,
): ViewTransform {
  const next = clampScale(scale * factor);
  return {
    scale: next,
    offset: {
      x: anchorX - ((anchorX - offset.x) * next) / scale,
      y: anchorY - ((anchorY - offset.y) * next) / scale,
    },
  };
}

/** The on-screen box for tile (x, y) at a displayed tile size of `tileDisp`.
 *
 *  Each edge is snapped to a whole pixel, and a tile's far edge is computed
 *  from the SAME expression as its neighbour's near edge -- so adjacent tiles
 *  abut exactly at fractional scales, with no seam and no overlap. Sizing a
 *  tile by rounding tileDisp itself instead would accumulate error across the
 *  grid and reopen the hairline gaps.
 */
export function tileRect(x: number, y: number, tileDisp: number): Rect {
  const left = Math.round(x * tileDisp);
  const top = Math.round(y * tileDisp);
  return {
    left,
    top,
    width: Math.round((x + 1) * tileDisp) - left,
    height: Math.round((y + 1) * tileDisp) - top,
  };
}

/** Distance from point p to the segment ab, everything in the same units. */
function distToSegment(
  px: number, py: number,
  ax: number, ay: number,
  bx: number, by: number,
): number {
  const dx = bx - ax;
  const dy = by - ay;
  const len2 = dx * dx + dy * dy;
  // A degenerate segment (both ends coincide) is just a point.
  const t = len2 === 0 ? 0 : Math.min(1, Math.max(0, ((px - ax) * dx + (py - ay) * dy) / len2));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

/** Does a normalised polyline pass within `radius` of the circle at (cx, cy)?
 *
 *  The polyline is stored in [0..1] image coordinates but the eraser is a
 *  circle on screen, so the comparison has to happen in pixels: a normalised
 *  radius would be an ellipse on any non-square image, erasing more
 *  horizontally than vertically. Caller passes the image's rendered size and
 *  the circle in those same pixels.
 *
 *  Segments count, not just vertices — a long straight stroke has two points
 *  metres apart, and dragging the eraser across its middle must still hit it.
 */
export function polylineHitsCircle(
  points: [number, number][],
  imgW: number, imgH: number,
  cx: number, cy: number, radius: number,
): boolean {
  if (points.length === 0) return false;
  const at = (i: number): [number, number] => [points[i][0] * imgW, points[i][1] * imgH];
  if (points.length === 1) {
    const [x, y] = at(0);
    return Math.hypot(cx - x, cy - y) <= radius;
  }
  for (let i = 1; i < points.length; i++) {
    const [ax, ay] = at(i - 1);
    const [bx, by] = at(i);
    if (distToSegment(cx, cy, ax, ay, bx, by) <= radius) return true;
  }
  return false;
}

/** Blank margin around an image that marks may be drawn in, as a fraction of
 *  the image's width/height on each side. MUST match MARGIN in
 *  bot/core/markup_shape.py, which refuses coordinates outside it. */
export const MARKUP_MARGIN = 0.25;

/** A text mark's font size when its shape stores none, as a fraction of the
 *  image height, and the CSS line-height its lines are laid out with. Shared
 *  by the editor's text layer and the snapshot renderer. */
export const TEXT_DEFAULT_SIZE = 0.04;
export const TEXT_LINE_HEIGHT = 1.2;

/** A client point as normalised image coordinates within `rect`: 0..1 across
 *  the image, clamped to [-margin, 1 + margin]. Null for a zero-size rect,
 *  where the ratio would be NaN or Infinity. */
export function normPoint(
  clientX: number,
  clientY: number,
  rect: Rect,
  margin = 0,
): [number, number] | null {
  if (!rect.width || !rect.height) return null;
  // 0 - margin, not -margin: with no margin, -0 would leak out as the clamp
  // floor and fail an exact comparison against 0.
  const lo = 0 - margin;
  const clamp = (v: number) => Math.min(1 + margin, Math.max(lo, v));
  return [
    clamp((clientX - rect.left) / rect.width),
    clamp((clientY - rect.top) / rect.height),
  ];
}

/** Does `mark` lie under the circle at (cx, cy)? Everything in image pixels.
 *
 *  Shared by the eraser and the Move tool so "what is under the cursor" has one
 *  answer. Text has no stored box — it is HTML, sized by its own glyphs. Its
 *  anchor is the top-left, so the run is approximated as one line tall per line
 *  and roughly half an em per character, and the circle is tested against that
 *  rectangle. Erring generous is the right way round: a text mark you meant to
 *  keep is one Undo away. */
export function markHit(
  mark: MediaMark,
  imgW: number, imgH: number,
  cx: number, cy: number, r: number,
): boolean {
  if (mark.kind === "piece") return false; // pieces are picked by topMarkAt, never erased
  if (mark.kind === "stamp") {
    // A stamp is a square glyph of side size*imgH centred on its point; its
    // circumscribed disc is a fair grab area for every symbol.
    const [[sx, sy]] = mark.shape.points;
    return Math.hypot(cx - sx * imgW, cy - sy * imgH) <= (mark.shape.size ?? 0) * imgH / 2 + r;
  }
  if (mark.kind !== "text") return polylineHitsCircle(mark.shape.points, imgW, imgH, cx, cy, r);
  const fs = (mark.shape.size ?? TEXT_DEFAULT_SIZE) * imgH;
  const [[tx, ty]] = mark.shape.points;
  const lines = (mark.text ?? "").split("\n");
  const left = tx * imgW;
  const top = ty * imgH;
  const w = fs * 0.5 * Math.max(...lines.map((l) => l.length), 1);
  const h = fs * TEXT_LINE_HEIGHT * lines.length;
  const nx = Math.min(Math.max(cx, left), left + w);
  const ny = Math.min(Math.max(cy, top), top + h);
  return Math.hypot(cx - nx, cy - ny) <= r;
}

/** The topmost mark under the circle, or null. Marks paint in array order, so
 *  the last hit is the one the user sees on top. */
export function topMarkAt(
  marks: MediaMark[],
  imgW: number, imgH: number,
  cx: number, cy: number, r: number,
  isSolid: (m: MediaMark, u: number, v: number) => boolean = () => true,
): MediaMark | null {
  // Pieces paint beneath every other mark, so non-pieces are tried first, then
  // pieces topmost-first (locked ones too: the editor selects but won't drag), skipping
  // pixels isSolid says are see-through while a piece beneath is solid there.
  for (let i = marks.length - 1; i >= 0; i--) {
    if (markHit(marks[i], imgW, imgH, cx, cy, r)) return marks[i];
  }
  // The topmost piece whose box holds the point: the answer when none is solid there, so
  // a piece that is mostly see-through (thin lines, small letters) is still easy to pick up.
  let boxed: MediaMark | null = null;
  const stack = piecesUnder(marks);
  for (let i = stack.length - 1; i >= 0; i--) {
    // A see-through part of a piece gives way to a piece that is solid beneath it.
    const uv = pieceLocal(stack[i], imgW, imgH, cx, cy);
    if (!uv) continue;
    if (isSolid(stack[i], uv[0], uv[1])) return stack[i];
    boxed ??= stack[i];
  }
  return boxed;
}

/** Shrink a move delta so every translated point stays inside
 *  [-margin, 1 + margin]. The DELTA is clamped, never the points one by one,
 *  so a dragged shape slides to the edge intact instead of squashing against it. */
export function clampMove(
  points: [number, number][],
  dx: number, dy: number,
  margin: number,
): [number, number] {
  if (points.length === 0) return [dx, dy];
  const lo = 0 - margin, hi = 1 + margin;
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const clamp = (d: number, vals: number[]) =>
    Math.min(hi - Math.max(...vals), Math.max(lo - Math.min(...vals), d));
  return [clamp(dx, xs), clamp(dy, ys)];
}

export function translatePoints(points: [number, number][], dx: number, dy: number): [number, number][] {
  return points.map(([x, y]) => [x + dx, y + dy]);
}

/** How far a wheel event pans, in screen px. Line and page modes are scaled to
 *  px; Shift turns the vertical wheel into a horizontal pan (some browsers
 *  already do that, so take whichever of deltaY / deltaX is set). */
export function wheelPanDelta(
  e: { deltaX: number; deltaY: number; deltaMode: number; shiftKey: boolean },
  pageHeight: number,
): { dx: number; dy: number } {
  const k = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? pageHeight : 1;
  const dx = (e.shiftKey ? e.deltaY || e.deltaX : e.deltaX) * k;
  const dy = (e.shiftKey ? 0 : e.deltaY) * k;
  return { dx, dy };
}

/** Whether a pointer press starts a pan: the middle button, or the left button
 *  with Space held or Ctrl down. The same in both editors. */
export function isPanPress(e: { button: number; ctrlKey: boolean }, spaceHeld: boolean): boolean {
  return e.button === 1 || (e.button === 0 && (spaceHeld || e.ctrlKey));
}

/** Zoom limits relative to Fit: half of Fit out, eight times Fit in. */
export function clampFitZoom(scale: number, fitScale: number): number {
  return Math.min(8 * fitScale, Math.max(0.5 * fitScale, scale));
}

/** Whether keys aimed at this target are text being typed. */
export function isTypingTarget(t: EventTarget | null): boolean {
  if (!t) return false;
  const el = t as { tagName?: string; isContentEditable?: boolean };
  return el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable === true;
}
