// Stacking jigsaw pieces: which piece draws above which. A piece's order is its
// optional `z` (missing counts as 0); ties fall back to stored order (see
// piecesUnder). Forward / Backward step past the next piece that actually
// overlaps it, so one click always changes what is visible; To front / To back
// go past every piece. Each returns the new z to save, or null when the move
// is not available.
import type { MediaMark } from "../types";
import { layerCorners } from "./overlay/geometry";
import { pieceToLayer, pieceZ, piecesUnder } from "./pieces";

/** The pieces among `marks`, bottom first. */
export const stackOrder = (marks: MediaMark[]): MediaMark[] => piecesUnder(marks);

type Pt = { x: number; y: number };

/** Do two convex polygons overlap with positive area (touching edges do not count)? */
function polygonsOverlap(a: Pt[], b: Pt[]): boolean {
  for (const poly of [a, b]) {
    for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length];
      const nx = q.y - p.y, ny = p.x - q.x; // edge normal
      const range = (pts: Pt[]) => {
        let lo = Infinity, hi = -Infinity;
        for (const c of pts) { const d = c.x * nx + c.y * ny; lo = Math.min(lo, d); hi = Math.max(hi, d); }
        return [lo, hi];
      };
      const [alo, ahi] = range(a), [blo, bhi] = range(b);
      const eps = 1e-9 * Math.hypot(nx, ny) * Math.max(1, Math.abs(alo), Math.abs(ahi));
      if (ahi <= blo + eps || bhi <= alo + eps) return false; // a separating axis
    }
  }
  return true;
}

/** Do the two pieces' rotated rectangles overlap, on a board `boardW` x `boardH` px? */
export function overlaps(a: MediaMark, b: MediaMark, boardW: number, boardH: number): boolean {
  return polygonsOverlap(
    layerCorners(pieceToLayer(a, boardW, boardH)), layerCorners(pieceToLayer(b, boardW, boardH)));
}

/** The z that puts the piece one step past the next overlapping piece `dir` (+1 up, -1 down). */
function step(marks: MediaMark[], id: number, boardW: number, boardH: number, dir: 1 | -1): number | null {
  const order = stackOrder(marks);
  const at = order.findIndex((m) => m.id === id);
  if (at < 0) return null;
  let j = at + dir;
  while (j >= 0 && j < order.length && !overlaps(order[at], order[j], boardW, boardH)) j += dir;
  if (j < 0 || j >= order.length) return null;
  const zj = pieceZ(order[j]);
  const beyond = order[j + dir];
  if (!beyond) return zj + dir;
  const zk = pieceZ(beyond);
  if (zk !== zj) return (zj + zk) / 2;
  // Tied with the piece beyond it: the only room is past the whole tied group, to the
  // next different z (or one step on from it).
  let n = j + dir;
  while (n >= 0 && n < order.length && pieceZ(order[n]) === zj) n += dir;
  const next = order[n] ? pieceZ(order[n]) : zj + 2 * dir;
  return (zj + next) / 2;
}

export const zForward = (marks: MediaMark[], id: number, boardW: number, boardH: number) =>
  step(marks, id, boardW, boardH, 1);
export const zBackward = (marks: MediaMark[], id: number, boardW: number, boardH: number) =>
  step(marks, id, boardW, boardH, -1);

/** Above every piece; null when it is already the top one. */
export function zToFront(marks: MediaMark[], id: number): number | null {
  const order = stackOrder(marks);
  if (order.length === 0 || order[order.length - 1].id === id) return null;
  return Math.max(...order.map(pieceZ)) + 1;
}

/** Below every piece; null when it is already the bottom one. */
export function zToBack(marks: MediaMark[], id: number): number | null {
  const order = stackOrder(marks);
  if (order.length === 0 || order[0].id === id) return null;
  return Math.min(...order.map(pieceZ)) - 1;
}

/** The z for `count` new pieces joining `marks`' pieces, in creation order, each on top of
 *  the last. The very first piece on a board gets none (stored order is enough). */
export function newPieceZs(marks: MediaMark[], count: number): (number | undefined)[] {
  const out: (number | undefined)[] = [];
  let top = marks.some((m) => m.kind === "piece")
    ? Math.max(...marks.filter((m) => m.kind === "piece").map(pieceZ)) : null;
  for (let i = 0; i < count; i++) {
    if (top == null) { out.push(undefined); top = 0; } else { top += 1; out.push(top); }
  }
  return out;
}
