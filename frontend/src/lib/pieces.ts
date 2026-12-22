// Geometry for jigsaw pieces: a piece is a MediaMark of kind "piece" whose
// shape holds its centre (normalised to the board), width (fraction of board
// width), aspect ratio (source height / width) and rotation. The overlay's
// Layer maths (handleAt / dragLayer) is reused by viewing a piece as a Layer
// in board pixels; these functions convert each way and hit-test directly.
import type { MediaMark } from "../types";
import type { Layer } from "./overlay/types";

/** A piece's Layer is given a nominal 1000-px-wide source so sx is small and
 *  the aspect (srcH / srcW = ar) is carried by the source, never by sx/sy. */
const SRC_W = 1000;

export function pieceToLayer(m: MediaMark, boardW: number, boardH: number): Layer {
  const [[x, y]] = m.shape.points;
  const ar = m.shape.ar ?? 1;
  const s = ((m.shape.w ?? 0) * boardW) / SRC_W;
  return {
    id: String(m.id), label: "", srcW: SRC_W, srcH: SRC_W * ar,
    cx: x * boardW, cy: y * boardH, sx: s, sy: s, rot: m.shape.rot ?? 0,
    opacity: 1, blend: "normal",
    crop: { x: 0, y: 0, w: SRC_W, h: SRC_W * ar },
    flipX: false, visible: true,
  };
}

/** Inverse of pieceToLayer. Aspect is kept: only sx decides the width. */
export function layerToPiece(
  l: Layer, boardW: number, boardH: number,
): { points: [[number, number]]; w: number; rot: number } {
  return { points: [[l.cx / boardW, l.cy / boardH]], w: (l.sx * SRC_W) / boardW, rot: l.rot };
}

/** The board-pixel point (x, y) in the piece's own box as u, v in 0..1 (0,0 the
 *  top-left of the unrotated image), or null when it lies outside the rotated rectangle. */
export function pieceLocal(m: MediaMark, boardW: number, boardH: number, x: number, y: number): [number, number] | null {
  const [[px, py]] = m.shape.points;
  const w = (m.shape.w ?? 0) * boardW;
  const h = w * (m.shape.ar ?? 1);
  const a = ((m.shape.rot ?? 0) * Math.PI) / 180;
  const dx = x - px * boardW, dy = y - py * boardH;
  // Rotate the offset by -rot to get it in the piece's own axes.
  const lx = dx * Math.cos(a) + dy * Math.sin(a);
  const ly = -dx * Math.sin(a) + dy * Math.cos(a);
  if (Math.abs(lx) > w / 2 || Math.abs(ly) > h / 2) return null;
  return [(lx + w / 2) / w, (ly + h / 2) / h];
}

/** Is the board-pixel point (x, y) inside the piece's rotated rectangle? */
export function pieceHit(m: MediaMark, boardW: number, boardH: number, x: number, y: number): boolean {
  return pieceLocal(m, boardW, boardH, x, y) !== null;
}

/** A piece's stacking value: its `z`, or 0 when it has none. */
export const pieceZ = (m: MediaMark): number => m.shape.z ?? 0;

/** Pieces paint beneath the pen/text/stamp marks, bottom first: ascending z, ties
 *  (and pieces with no z) in stored order. Drawing, hit-testing and the snapshot all
 *  use this one order. */
export const piecesUnder = (marks: MediaMark[]): MediaMark[] =>
  marks.filter((m) => m.kind === "piece")
    .map((m, i) => ({ m, i }))
    .sort((a, b) => pieceZ(a.m) - pieceZ(b.m) || a.i - b.i)
    .map((o) => o.m);
export const marksOver = (marks: MediaMark[]): MediaMark[] => marks.filter((m) => m.kind !== "piece");
