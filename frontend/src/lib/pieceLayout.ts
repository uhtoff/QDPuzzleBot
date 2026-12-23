// How a batch of new pieces is sized and placed: relative scale kept (a big picture stays
// bigger than a small one), the widest at most today's single-piece size, laid out as a loose
// grid (columns = ceil(sqrt(n)), as boardLayout does) fitted inside the visible area, which is
// itself held inside the board plus the server's margin so every centre is accepted.
import { pieceLimits, type Limits } from "./boardExtent";
import { PIECE_W, PIECE_W_MAX, PIECE_W_MIN } from "./pieceEdit";

/** Free space between cells, as a fraction of the biggest piece (as boardLayout's). */
const GAP = 0.1;

/** The smallest usable view, as a fraction of the board, either way. */
const MIN_VIEW = 0.05;

const round4 = (n: number) => Math.round(n * 10000) / 10000;

/** The visible area as normalised board coordinates (0..1 is the board), any zoom. */
export type Area = { left: number; top: number; right: number; bottom: number };

/** The board's scale so far: the median, over pieces already on it, of board px per source px
 *  (w x boardW / the source's natural width). Pieces whose source size is unknown are left out;
 *  null when none is known, so the caller fits the batch to the view instead. */
export function boardScale(
  existing: { w: number; naturalW: number | null | undefined }[], boardW: number,
): number | null {
  const ks = existing
    .filter((e) => e.naturalW != null && e.naturalW > 0 && e.w > 0)
    .map((e) => e.w * boardW / (e.naturalW as number))
    .sort((a, b) => a - b);
  if (ks.length === 0 || !(boardW > 0)) return null;
  const mid = Math.floor(ks.length / 2);
  return ks.length % 2 ? ks[mid] : (ks[mid - 1] + ks[mid]) / 2;
}

/** Every picture given the width of the widest (its height from its own aspect ratio, rounded). */
export function sameWidthSizes(sizes: { w: number; h: number }[]): { w: number; h: number }[] {
  const maxW = Math.max(...sizes.map((s) => s.w));
  return sizes.map((s) => ({ w: maxW, h: Math.round(s.h * maxW / s.w) }));
}

/** `sizes` are natural px (only their ratios matter). Returns fraction-of-board widths and
 *  normalised centres, in order. `view` is clipped to the board plus margin first. */
export function layoutPieceBatch(
  sizes: { w: number; h: number }[], view: Area, boardW: number, boardH: number,
  /** Board px per natural px, to keep the board's existing scale; omitted, the batch is fitted to the view. */
  scale?: number | null,
  /** Where a centre may go: the board as it is now (grown or not) plus its margin. */
  limits: Limits = pieceLimits(),
): { widths: number[]; points: [number, number][] } {
  if (sizes.length === 0) return { widths: [], points: [] };
  const cx_ = (v: number) => Math.max(limits.x0, Math.min(limits.x1, v));
  const cy_ = (v: number) => Math.max(limits.y0, Math.min(limits.y1, v));
  let a = { left: cx_(view.left), right: cx_(view.right), top: cy_(view.top), bottom: cy_(view.bottom) };
  // A sliver, an inverted or a wholly off-board view is no place to lay pieces: use the board.
  if (!(a.right - a.left >= MIN_VIEW) || !(a.bottom - a.top >= MIN_VIEW)) a = { left: 0, top: 0, right: 1, bottom: 1 };
  const areaW = (a.right - a.left) * boardW, areaH = (a.bottom - a.top) * boardH;
  // Sizes are floored so a zero or negative one cannot make the scale NaN or Infinity.
  sizes = sizes.map((s) => ({ w: Math.max(1, s.w), h: Math.max(1, s.h) }));
  const n = sizes.length;
  let cols = Math.ceil(Math.sqrt(n)), rows = Math.ceil(n / cols);
  const maxW = Math.max(...sizes.map((s) => s.w)), maxH = Math.max(...sizes.map((s) => s.h));
  const cellW = maxW * (1 + GAP), cellH = maxH * (1 + GAP);
  // One scale for all: the widest at most PIECE_W, the whole grid inside the area.
  // With the board's scale given, that scale instead: the grid may pass the view (the user zooms out).
  const k = scale != null && scale > 0 ? scale
    : Math.min(PIECE_W * boardW / maxW, areaW / (cols * cellW), areaH / (rows * cellH));
  // At the board's scale a grid can be wider than the board plus margin: fewer columns, more rows.
  if (scale != null && scale > 0) {
    cols = Math.min(cols, Math.max(1, Math.floor((limits.x1 - limits.x0) * boardW / (cellW * k))));
    rows = Math.ceil(n / cols);
  }
  const gridW = cols * cellW * k, gridH = rows * cellH * k;
  // Centred in the view; one too big for it starts at the view's top left.
  const x0 = a.left * boardW + Math.max(0, (areaW - gridW) / 2), y0 = a.top * boardH + Math.max(0, (areaH - gridH) / 2);
  // Centres along one axis: pitch `p` from the first cell, kept inside lo..hi (px) by moving the
  // start back and, if the run is still too long, packing the cells closer (overlapping, but apart),
  // so no two centres land on the same clamped edge point.
  const axis = (start: number, p: number, count: number, loPx: number, hiPx: number) => {
    const first = Math.max(loPx, Math.min(hiPx - (count - 1) * p, start + p / 2));
    const pitch = count > 1 ? Math.min(p, (hiPx - first) / (count - 1)) : p;
    return (i: number) => Math.min(hiPx, Math.max(loPx, first + i * pitch));
  };
  const cx = axis(x0, cellW * k, cols, limits.x0 * boardW, limits.x1 * boardW);
  const cy = axis(y0, cellH * k, rows, limits.y0 * boardH, limits.y1 * boardH);
  return {
    widths: sizes.map((s) => Math.min(PIECE_W_MAX, Math.max(PIECE_W_MIN, round4(s.w * k / boardW)))),
    points: sizes.map((_, i) => [
      round4(cx(i % cols) / boardW),
      round4(cy(Math.floor(i / cols)) / boardH),
    ]),
  };
}
