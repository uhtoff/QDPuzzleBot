// Selecting several things at once in mark-up (jigsaw pieces and ink, text and stamps alike) and
// moving them together: what a dragged box takes, how a group moves (one delta for all, so the
// layout is kept), and what the group's Lock button does. Board px are the editor's own
// (unzoomed) image px.
import { boardLimits, holdMove, type Limits } from "./boardExtent";
import { layerBounds } from "./overlay/geometry";
import { piecesUnder, pieceToLayer } from "./pieces";
import type { MediaMark } from "../types";

export type Box = { x: number; y: number; w: number; h: number };

/** The ids with `id` added, or taken out if it was there (Shift+click). */
export const toggleSelected = (ids: number[], id: number): number[] =>
  (ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id]);

/** The box between two corners, whichever way it was dragged. */
export const boxBetween = (a: { x: number; y: number }, b: { x: number; y: number }): Box =>
  ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y) });

/** The upright box around one mark (board px). A piece by its turned corners; a stamp by its
 *  size; ink by its points; text by its anchor and one line of its size (its width is not
 *  measured here). */
export function markBounds(m: MediaMark, boardW: number, boardH: number): Box {
  if (m.kind === "piece") return layerBounds(pieceToLayer(m, boardW, boardH));
  const xs = m.shape.points.map((p) => p[0] * boardW), ys = m.shape.points.map((p) => p[1] * boardH);
  const x = Math.min(...xs), y = Math.min(...ys);
  const box = { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
  const size = (m.shape.size ?? 0) * boardH;
  if (m.kind === "stamp") return { x: x - size / 2, y: y - size / 2, w: size, h: size };
  if (m.kind === "text") return { x, y, w: size, h: size };
  return box;
}

/** The marks a dragged box touches (board px): pieces first, bottom of the stack first, then
 *  the other marks in stored order. A turned piece counts by the upright box around it. */
export function marksInBox(marks: MediaMark[], boardW: number, boardH: number, box: Box): number[] {
  return [...piecesUnder(marks), ...marks.filter((m) => m.kind !== "piece")].filter((m) => {
    const b = markBounds(m, boardW, boardH);
    return b.x <= box.x + box.w && b.x + b.w >= box.x && b.y <= box.y + box.h && b.y + b.h >= box.y;
  }).map((m) => m.id);
}

/** The upright box around several marks (board px), or null for none. */
export function groupBounds(marks: MediaMark[], boardW: number, boardH: number): Box | null {
  if (marks.length === 0) return null;
  const bs = marks.map((m) => markBounds(m, boardW, boardH));
  const x = Math.min(...bs.map((b) => b.x)), y = Math.min(...bs.map((b) => b.y));
  return { x, y, w: Math.max(...bs.map((b) => b.x + b.w)) - x, h: Math.max(...bs.map((b) => b.y + b.h)) - y };
}

/** A mark as it is drawn mid-move: its points, and for a piece its width and turn. */
export type Moved = { points: [number, number][]; w?: number; rot?: number };

/** Every mark of a group moved by one delta (fractions of the board). The DELTA is held back
 *  so that no point of any of them (a piece's centre, every point of a stroke) leaves `limits`
 *  (the board as it is now, plus its margin): the group stops at the edge together and its
 *  layout is kept, where clamping each would squash it. */
export function groupMove(
  starts: MediaMark[], dx: number, dy: number, limits: Limits = boardLimits(),
): Map<number, Moved> {
  const [cx, cy] = holdMove(starts.flatMap((m) => m.shape.points), dx, dy, limits);
  return new Map(starts.map((m) => [m.id, {
    points: m.shape.points.map(([x, y]) => [x + cx, y + cy] as [number, number]),
    ...(m.kind === "piece" ? { w: m.shape.w ?? 0, rot: m.shape.rot ?? 0 } : {}),
  }]));
}

/** What a group's lock button does, for its pieces (only pieces lock): lock the ones still
 *  unlocked, or, when every piece is locked, unlock them all. Null when it holds no piece. */
export function groupLock(marks: MediaMark[]): { locked: boolean; ids: number[] } | null {
  const pieces = marks.filter((m) => m.kind === "piece");
  if (pieces.length === 0) return null;
  const open = pieces.filter((m) => !m.shape.locked);
  return open.length > 0 ? { locked: true, ids: open.map((m) => m.id) } : { locked: false, ids: pieces.map((m) => m.id) };
}

/** What the group's bar says it holds: "3 pieces", "2 marks", "3 pieces, 1 mark". */
export function groupLabel(marks: MediaMark[]): string {
  const p = marks.filter((m) => m.kind === "piece").length, k = marks.length - p;
  const say = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
  return [p > 0 ? say(p, "piece") : "", k > 0 ? say(k, "mark") : ""].filter(Boolean).join(", ");
}
