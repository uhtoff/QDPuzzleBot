// How a batch of new pieces is sized and placed: relative scale kept (a big picture stays
// bigger than a small one), the widest at most today's single-piece size, laid out as a loose
// grid (columns = ceil(sqrt(n)), as boardLayout does) fitted inside the visible area, which is
// itself held inside the board plus the server's margin so every centre is accepted.
import { MARKUP_MARGIN } from "./canvasMath";
import { PIECE_W, PIECE_W_MAX, PIECE_W_MIN } from "./pieceEdit";

/** Free space between cells, as a fraction of the biggest piece (as boardLayout's). */
const GAP = 0.1;

/** The smallest usable view, as a fraction of the board, either way. */
const MIN_VIEW = 0.05;

const round4 = (n: number) => Math.round(n * 10000) / 10000;

/** The visible area as normalised board coordinates (0..1 is the board), any zoom. */
export type Area = { left: number; top: number; right: number; bottom: number };

/** `sizes` are natural px (only their ratios matter). Returns fraction-of-board widths and
 *  normalised centres, in order. `view` is clipped to the board plus margin first. */
export function layoutPieceBatch(
  sizes: { w: number; h: number }[], view: Area, boardW: number, boardH: number,
): { widths: number[]; points: [number, number][] } {
  if (sizes.length === 0) return { widths: [], points: [] };
  const lo = -MARKUP_MARGIN, hi = 1 + MARKUP_MARGIN;
  const c = (v: number) => Math.max(lo, Math.min(hi, v));
  let a = { left: c(view.left), right: c(view.right), top: c(view.top), bottom: c(view.bottom) };
  // A sliver, an inverted or a wholly off-board view is no place to lay pieces: use the board.
  if (!(a.right - a.left >= MIN_VIEW) || !(a.bottom - a.top >= MIN_VIEW)) a = { left: 0, top: 0, right: 1, bottom: 1 };
  const areaW = (a.right - a.left) * boardW, areaH = (a.bottom - a.top) * boardH;
  // Sizes are floored so a zero or negative one cannot make the scale NaN or Infinity.
  sizes = sizes.map((s) => ({ w: Math.max(1, s.w), h: Math.max(1, s.h) }));
  const n = sizes.length;
  const cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const maxW = Math.max(...sizes.map((s) => s.w)), maxH = Math.max(...sizes.map((s) => s.h));
  const cellW = maxW * (1 + GAP), cellH = maxH * (1 + GAP);
  // One scale for all: the widest at most PIECE_W, the whole grid inside the area.
  const k = Math.min(PIECE_W * boardW / maxW, areaW / (cols * cellW), areaH / (rows * cellH));
  const gridW = cols * cellW * k, gridH = rows * cellH * k;
  const x0 = a.left * boardW + (areaW - gridW) / 2, y0 = a.top * boardH + (areaH - gridH) / 2;
  const clamp = (v: number) => Math.min(hi, Math.max(lo, v));
  return {
    widths: sizes.map((s) => Math.min(PIECE_W_MAX, Math.max(PIECE_W_MIN, round4(s.w * k / boardW)))),
    points: sizes.map((_, i) => [
      round4(clamp((x0 + (i % cols) * cellW * k + (cellW * k) / 2) / boardW)),
      round4(clamp((y0 + Math.floor(i / cols) * cellH * k + (cellH * k) / 2) / boardH)),
    ]),
  };
}
