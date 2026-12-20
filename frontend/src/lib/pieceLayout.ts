// How a batch of new pieces is sized and placed: relative scale kept (a big picture stays
// bigger than a small one), the widest at most today's single-piece size, laid out as a loose
// grid (columns = ceil(sqrt(n)), as boardLayout does) fitted inside the visible area, which is
// itself held inside the board plus the server's margin so every centre is accepted.
import { MARKUP_MARGIN } from "./canvasMath";
import { PIECE_W, PIECE_W_MAX, PIECE_W_MIN } from "./pieceEdit";

/** Free space between cells, as a fraction of the biggest piece (as boardLayout's). */
const GAP = 0.1;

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
  const a = {
    left: Math.max(lo, Math.min(hi, view.left)), right: Math.max(lo, Math.min(hi, view.right)),
    top: Math.max(lo, Math.min(hi, view.top)), bottom: Math.max(lo, Math.min(hi, view.bottom)),
  };
  const areaW = (a.right - a.left) * boardW, areaH = (a.bottom - a.top) * boardH;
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
