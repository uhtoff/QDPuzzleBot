import { PIECE_W_MAX, PIECE_W_MIN } from "./pieceEdit";

/** The plain board a new jigsaw is built on: its size, and where each piece starts. */

export const BOARD_MIN_W = 2000;
export const BOARD_MIN_H = 1500;
/** Longest side of a board. Copy / Post already shrink to this, and staying under 16 Mpx keeps
 *  the board off the slow tiled path. */
export const BOARD_MAX_SIDE = 4096;
/** The three board colours. */
export const BOARD_COLOURS = [
  { name: "White", value: "#ffffff" },
  { name: "Light grey", value: "#d9d9d9" },
  { name: "Dark grey", value: "#3a3a3a" },
] as const;

const GAP = 0.1;

/** Natural size of an image, or null if it will not load. */
export function naturalSize(url: string): Promise<{ w: number; h: number } | null> {
  return new Promise((done) => {
    const im = new Image();
    im.onload = () => done(im.naturalWidth && im.naturalHeight ? { w: im.naturalWidth, h: im.naturalHeight } : null);
    im.onerror = () => done(null);
    im.src = url;
  });
}

/** Board size and each piece's start, from the pieces' natural sizes (px). A loose grid in row
 *  order (columns = ceil(sqrt(n)), a 10% gap), centred in a board with as much free space again
 *  (x sqrt 2 each side); everything scales down together if the longest side would pass 4096.
 *  `placed` is normalised to the board, with `w` a fraction of the board's width. */
export function boardLayout(pieces: { w: number; h: number }[]): {
  boardW: number; boardH: number; placed: { cx: number; cy: number; w: number }[];
} {
  if (pieces.length === 0) return { boardW: BOARD_MIN_W, boardH: BOARD_MIN_H, placed: [] };
  const cols = Math.ceil(Math.sqrt(pieces.length));
  const rows = Math.ceil(pieces.length / cols);
  const cellW = Math.max(...pieces.map((p) => p.w)) * (1 + GAP);
  const cellH = Math.max(...pieces.map((p) => p.h)) * (1 + GAP);
  const gridW = cols * cellW, gridH = rows * cellH;
  let boardW = Math.max(BOARD_MIN_W, gridW * Math.SQRT2);
  let boardH = Math.max(BOARD_MIN_H, gridH * Math.SQRT2);
  const k = Math.min(1, BOARD_MAX_SIDE / Math.max(boardW, boardH));
  const x0 = (boardW - gridW) / 2, y0 = (boardH - gridH) / 2;
  const placed = pieces.map((p, i) => ({
    cx: (x0 + (i % cols) * cellW + cellW / 2) / boardW,
    cy: (y0 + Math.floor(i / cols) * cellH + cellH / 2) / boardH,
    // The server refuses a width outside its range (a tiny picture beside a huge one).
    w: Math.min(PIECE_W_MAX, Math.max(PIECE_W_MIN, p.w / boardW)),
  }));
  boardW = Math.max(1, Math.round(boardW * k));
  boardH = Math.max(1, Math.round(boardH * k));
  return { boardW, boardH, placed };
}
