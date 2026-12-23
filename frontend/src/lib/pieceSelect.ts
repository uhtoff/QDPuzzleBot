// Selecting several jigsaw pieces at once in mark-up, and moving them together: which pieces a
// dragged box takes, how a group moves (one delta for all, so the layout is kept), and what the
// group's Lock button does. Board px are the editor's own (unzoomed) image px.
import { pieceLimits, type Limits } from "./boardExtent";
import { layerBounds } from "./overlay/geometry";
import type { PieceGeometry } from "./pieceEdit";
import { piecesUnder, pieceToLayer } from "./pieces";
import type { MediaMark } from "../types";

export type Box = { x: number; y: number; w: number; h: number };

/** The ids with `id` added, or taken out if it was there (Shift+click). */
export const toggleSelected = (ids: number[], id: number): number[] =>
  (ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id]);

/** The box between two corners, whichever way it was dragged. */
export const boxBetween = (a: { x: number; y: number }, b: { x: number; y: number }): Box =>
  ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y) });

const pieceBounds = (m: MediaMark, boardW: number, boardH: number): Box => layerBounds(pieceToLayer(m, boardW, boardH));

/** The pieces a dragged box touches (board px), bottom of the stack first. A turned piece
 *  counts by the upright box around it. */
export function piecesInBox(marks: MediaMark[], boardW: number, boardH: number, box: Box): number[] {
  return piecesUnder(marks).filter((m) => {
    const b = pieceBounds(m, boardW, boardH);
    return b.x <= box.x + box.w && b.x + b.w >= box.x && b.y <= box.y + box.h && b.y + b.h >= box.y;
  }).map((m) => m.id);
}

/** The upright box around several pieces (board px), or null for none. */
export function groupBounds(marks: MediaMark[], boardW: number, boardH: number): Box | null {
  if (marks.length === 0) return null;
  const bs = marks.map((m) => pieceBounds(m, boardW, boardH));
  const x = Math.min(...bs.map((b) => b.x)), y = Math.min(...bs.map((b) => b.y));
  return { x, y, w: Math.max(...bs.map((b) => b.x + b.w)) - x, h: Math.max(...bs.map((b) => b.y + b.h)) - y };
}

/** Every piece of a group moved by one delta (fractions of the board). The DELTA is held back
 *  so that no centre leaves `limits` (the board as it is now, plus its margin): the group stops
 *  at the edge together and its layout is kept, where clamping each piece would squash it. */
export function groupMove(
  starts: MediaMark[], dx: number, dy: number, limits: Limits = pieceLimits(),
): Map<number, PieceGeometry> {
  const xs = starts.map((m) => m.shape.points[0][0]), ys = starts.map((m) => m.shape.points[0][1]);
  const hold = (d: number, vals: number[], lo: number, hi: number) =>
    Math.min(hi - Math.max(...vals), Math.max(lo - Math.min(...vals), d));
  const cx = hold(dx, xs, limits.x0, limits.x1), cy = hold(dy, ys, limits.y0, limits.y1);
  return new Map(starts.map((m) => {
    const [x, y] = m.shape.points[0];
    return [m.id, { points: [[x + cx, y + cy]], w: m.shape.w ?? 0, rot: m.shape.rot ?? 0 }];
  }));
}

/** What a group's lock button does: lock the ones still unlocked, or, when every piece is
 *  locked, unlock them all. Null for an empty group. */
export function groupLock(marks: MediaMark[]): { locked: boolean; ids: number[] } | null {
  if (marks.length === 0) return null;
  const open = marks.filter((m) => !m.shape.locked);
  return open.length > 0 ? { locked: true, ids: open.map((m) => m.id) } : { locked: false, ids: marks.map((m) => m.id) };
}
