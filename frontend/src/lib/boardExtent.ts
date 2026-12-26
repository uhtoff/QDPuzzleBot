// A board that grows to hold its pieces. The picture itself never changes: where a jigsaw piece
// reaches past the picture's edge, the board is drawn (on screen, in the thumbnail and in
// exports) that much bigger on that side, with spare room, and it shrinks back as the pieces
// come back in. Nothing is stored: the size follows from where the pieces are.
// All fractions are of the picture's own width (x) or height (y).
import { MARKUP_MARGIN } from "./canvasMath";
import { layerBounds } from "./overlay/geometry";
import { pieceToLayer } from "./pieces";
import type { MediaMark } from "../types";

/** How far outside the picture a piece's centre may sit, on each side. MUST match MARK_REACH
 *  in bot/core/markup_shape.py, which refuses a centre beyond it. */
export const MARK_REACH = 4;
/** Spare board beyond the outermost piece on a side that has grown. */
export const BOARD_PAD = 0.25;

/** How far the board reaches beyond the picture on each side (0 = the picture's own edge). */
export type Grow = { l: number; t: number; r: number; b: number };
export const NO_GROW: Grow = { l: 0, t: 0, r: 0, b: 0 };
/** The range a piece's centre is held in, normalised to the picture. */
export type Limits = { x0: number; x1: number; y0: number; y1: number };

const round4 = (n: number) => Math.round(n * 1e4) / 1e4;
/** The board plus its margin never passes what the server accepts. */
const MAX_GROW = MARK_REACH - MARKUP_MARGIN;

/** The board's growth for these marks. `boardW` / `boardH` need only be in proportion.
 *
 *  Pieces grow it: on each side, as far as the furthest piece reaches past the picture, plus
 *  spare room; nothing on a side no piece passes.
 *
 *  Ink, text and stamps hold it: they may be drawn anywhere on the board and in the band around
 *  it, so the board stays big enough that none of them falls outside that band (a mark inside
 *  the picture's own band, where they have always been allowed, asks for nothing). They are
 *  counted by their points: a stroke's width and a text's box are not measured. */
export function boardGrow(marks: MediaMark[], boardW: number, boardH: number): Grow {
  if (!(boardW > 0 && boardH > 0)) return NO_GROW;
  let l = 0, t = 0, r = 0, b = 0; // pieces: how far past the picture
  let il = 0, it = 0, ir = 0, ib = 0; // other marks: the same
  for (const m of marks) {
    if (m.kind !== "piece") {
      for (const [x, y] of m.shape.points) {
        il = Math.max(il, -x); it = Math.max(it, -y);
        ir = Math.max(ir, x - 1); ib = Math.max(ib, y - 1);
      }
      continue;
    }
    const box = layerBounds(pieceToLayer(m, boardW, boardH));
    l = Math.max(l, -box.x / boardW);
    t = Math.max(t, -box.y / boardH);
    r = Math.max(r, (box.x + box.w) / boardW - 1);
    b = Math.max(b, (box.y + box.h) / boardH - 1);
  }
  const side = (over: number, ink: number) => round4(Math.min(MAX_GROW, Math.max(
    over > 1e-6 ? over + BOARD_PAD : 0, ink - MARKUP_MARGIN > 1e-6 ? ink - MARKUP_MARGIN : 0)));
  const g = { l: side(l, il), t: side(t, it), r: side(r, ir), b: side(b, ib) };
  return g.l || g.t || g.r || g.b ? g : NO_GROW;
}

export const sameGrow = (a: Grow, b: Grow): boolean => a.l === b.l && a.t === b.t && a.r === b.r && a.b === b.b;

/** Where a mark may go (a piece's centre, any point of ink): anywhere on the board as it is
 *  now, plus the margin around it. Dropping a piece out there is what grows the board for the
 *  next move. */
export function boardLimits(grow: Grow = NO_GROW): Limits {
  return {
    x0: -(grow.l + MARKUP_MARGIN), x1: 1 + grow.r + MARKUP_MARGIN,
    y0: -(grow.t + MARKUP_MARGIN), y1: 1 + grow.b + MARKUP_MARGIN,
  };
}

/** The grown board with its margin, as a box in the picture's own rendered px, relative to the
 *  picture's top-left (so x and y are negative). */
export function extentBox(grow: Grow, imgW: number, imgH: number, margin = MARKUP_MARGIN) {
  return {
    x: -(grow.l + margin) * imgW, y: -(grow.t + margin) * imgH,
    w: (1 + grow.l + grow.r + 2 * margin) * imgW, h: (1 + grow.t + grow.b + 2 * margin) * imgH,
  };
}

/** The zoom at which the grown board and its margin fit the frame. The picture is laid out so
 *  that it and its own margin fit at zoom 1, so this is 1 for a board that has not grown and
 *  never more than 1. */
export function fitZoom(grow: Grow, imgW: number, imgH: number, frameW: number, frameH: number): number {
  if (sameGrow(grow, NO_GROW) || !(imgW > 0 && imgH > 0 && frameW > 0 && frameH > 0)) return 1;
  const box = extentBox(grow, imgW, imgH);
  return Math.min(1, frameW / box.w, frameH / box.h);
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** A client point as coordinates normalised to the picture's `rect`, held inside `limits`.
 *  Null for a zero-size rect, where the ratio would be NaN or Infinity. */
export function normIn(
  clientX: number, clientY: number, rect: { left: number; top: number; width: number; height: number },
  limits: Limits,
): [number, number] | null {
  if (!rect.width || !rect.height) return null;
  return [
    clamp((clientX - rect.left) / rect.width, limits.x0, limits.x1),
    clamp((clientY - rect.top) / rect.height, limits.y0, limits.y1),
  ];
}

/** A move delta held back so that every one of `points` stays inside `limits`. The DELTA is
 *  held, never the points one by one, so what is moved slides to the edge intact (and a group
 *  stops there together) instead of squashing against it. Points already outside are not
 *  pulled in by a move the other way. */
export function holdMove(points: [number, number][], dx: number, dy: number, limits: Limits): [number, number] {
  if (points.length === 0) return [dx, dy];
  const hold = (d: number, vals: number[], lo: number, hi: number) => {
    const min = Math.min(...vals), max = Math.max(...vals);
    return Math.min(Math.max(0, hi - max), Math.max(Math.min(0, lo - min), d));
  };
  return [hold(dx, points.map((p) => p[0]), limits.x0, limits.x1), hold(dy, points.map((p) => p[1]), limits.y0, limits.y1)];
}
