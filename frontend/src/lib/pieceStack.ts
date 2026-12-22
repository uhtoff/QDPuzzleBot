// Stacking jigsaw pieces: which piece draws above which. A piece's order is its
// optional `z` (missing counts as 0); ties fall back to stored order (see
// piecesUnder). Forward / Backward step past the next piece that actually
// overlaps it, so one click always changes what is visible; To front / To back
// go past every piece. Each returns the saves that carry it out (usually one
// z; a board whose pieces tie is renumbered first), or null when the move is not available.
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

/** Saves that carry out one stacking action: each piece whose z must change, and its new z. */
export type StackPlan = { id: number; z: number }[];

/** The pieces in the order they would stack with `plan` applied. */
const orderAfter = (marks: MediaMark[], plan: StackPlan): number[] => {
  const z = new Map(plan.map((p) => [p.id, p.z]));
  return stackOrder(marks.map((m) => (z.has(m.id) ? { ...m, shape: { ...m.shape, z: z.get(m.id) } } : m)))
    .map((m) => m.id);
};

/** Values for the unlocked pieces so that `target` (ids, bottom first) becomes the stack,
 *  leaving every locked piece's z alone: unlocked runs between two locked pieces are spread
 *  evenly (fractionally) between their z values. Null when a run sits between two locked
 *  pieces that tie, where no value fits. */
function renumber(marks: MediaMark[], target: number[]): StackPlan | null {
  const by = new Map(marks.map((m) => [m.id, m]));
  const out: StackPlan = [];
  let run: number[] = [];
  let low: number | null = null; // z of the locked piece below the run
  const flush = (high: number | null): boolean => {
    const m = run.length;
    run.forEach((id, k) => {
      let z: number;
      if (low == null && high == null) z = k;
      else if (low == null) z = (high as number) - m + k;
      else if (high == null) z = low + k + 1;
      else z = low + ((high - low) * (k + 1)) / (m + 1);
      if (pieceZ(by.get(id) as MediaMark) !== z) out.push({ id, z });
    });
    const ok = m === 0 || low == null || high == null || high > low;
    run = [];
    return ok;
  };
  for (const id of target) {
    const m = by.get(id) as MediaMark;
    if (!m.shape.locked) { run.push(id); continue; }
    if (!flush(pieceZ(m))) return null;
    low = pieceZ(m);
  }
  return flush(null) ? out : null;
}

/** A plan that puts the stack in the `target` order: the single z change `quick`, when it does
 *  the job, else a renumbering of the unlocked pieces (a board whose pieces tie, as every board
 *  made before stacking does, cannot be reordered by one midpoint). */
function plan(marks: MediaMark[], id: number, target: number[], quick: number | null): StackPlan | null {
  if (quick != null) {
    const one = [{ id, z: quick }];
    if (orderAfter(marks, one).join() === target.join()) return one;
  }
  const full = renumber(marks, target);
  return full && orderAfter(marks, full).join() === target.join() ? full : null;
}

/** One step past the next overlapping piece `dir` (+1 up, -1 down). */
function step(marks: MediaMark[], id: number, boardW: number, boardH: number, dir: 1 | -1): StackPlan | null {
  const order = stackOrder(marks);
  const at = order.findIndex((m) => m.id === id);
  if (at < 0 || order[at].shape.locked) return null;
  let j = at + dir;
  while (j >= 0 && j < order.length && !overlaps(order[at], order[j], boardW, boardH)) j += dir;
  if (j < 0 || j >= order.length) return null;
  const zj = pieceZ(order[j]);
  const beyond = order[j + dir];
  const quick = !beyond ? zj + dir : (zj + pieceZ(beyond)) / 2;
  const ids = order.map((m) => m.id).filter((x) => x !== id);
  ids.splice(ids.indexOf(order[j].id) + (dir === 1 ? 1 : 0), 0, id);
  return plan(marks, id, ids, quick);
}

export const zForward = (marks: MediaMark[], id: number, boardW: number, boardH: number) =>
  step(marks, id, boardW, boardH, 1);
export const zBackward = (marks: MediaMark[], id: number, boardW: number, boardH: number) =>
  step(marks, id, boardW, boardH, -1);

/** Above every piece; null when it is already the top one (or locked). */
export function zToFront(marks: MediaMark[], id: number): StackPlan | null {
  const order = stackOrder(marks);
  const me = order.find((m) => m.id === id);
  if (!me || me.shape.locked || order[order.length - 1].id === id) return null;
  return plan(marks, id, [...order.map((m) => m.id).filter((x) => x !== id), id],
    Math.max(...order.map(pieceZ)) + 1);
}

/** Below every piece; null when it is already the bottom one (or locked). */
export function zToBack(marks: MediaMark[], id: number): StackPlan | null {
  const order = stackOrder(marks);
  const me = order.find((m) => m.id === id);
  if (!me || me.shape.locked || order[0].id === id) return null;
  return plan(marks, id, [id, ...order.map((m) => m.id).filter((x) => x !== id)],
    Math.min(...order.map(pieceZ)) - 1);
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
