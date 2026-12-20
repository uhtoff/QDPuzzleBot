// How a batch of new pieces is sized and placed: relative scale kept (a big
// picture stays bigger than a small one), the widest at today's single-piece
// size, the whole row within the visible width, laid out as one loose row.
import { PIECE_W, PIECE_W_MAX, PIECE_W_MIN } from "./pieceEdit";

/** Gap between neighbours in the row, as a fraction of the board's width. */
export const PIECE_GAP = 0.01;

const round4 = (n: number) => Math.round(n * 10000) / 10000;

/** Fraction-of-board widths for a batch, in order. One scale for all (ratios kept): the
 *  widest piece is at most PIECE_W, and the row (with gaps) fits `viewW` board px. */
export function batchPieceWidths(sizes: { w: number; h: number }[], viewW: number, boardW: number): number[] {
  if (sizes.length === 0) return [];
  const sumW = sizes.reduce((s, z) => s + z.w, 0);
  const maxW = Math.max(...sizes.map((z) => z.w));
  const room = Math.max(0, viewW / boardW - PIECE_GAP * (sizes.length - 1));
  const k = Math.min(PIECE_W / maxW, room / sumW);
  return sizes.map((z) => Math.min(PIECE_W_MAX, Math.max(PIECE_W_MIN, z.w * k)));
}

/** Centres for a row of pieces of these widths, the row centred on `centre`. */
export function pieceRowPoints(centre: [number, number], widths: number[]): [number, number][] {
  const total = widths.reduce((s, w) => s + w, 0) + PIECE_GAP * (widths.length - 1);
  let x = centre[0] - total / 2;
  return widths.map((w) => {
    const p: [number, number] = [round4(x + w / 2), centre[1]];
    x += w + PIECE_GAP;
    return p;
  });
}
