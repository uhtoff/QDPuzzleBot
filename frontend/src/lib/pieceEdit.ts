// Editing a jigsaw piece in mark-up: which handle a press lands on, what a drag
// does to the piece, and what PATCH that makes. Board px are the editor's own
// (unzoomed) image px; the overlay's Layer maths does the work (see pieces.ts).
import type { ViewTransform } from "./canvasMath";
import { boardLimits, type Limits } from "./boardExtent";
import { HANDLE_PX, dragLayer, handleAt, handlePoints, normalizeDeg } from "./overlay/geometry";
import type { Point } from "./overlay/types";
import { layerToPiece, pieceToLayer } from "./pieces";
import type { MarkPatch } from "./markupCache";
import type { MediaMark } from "../types";

/** A new piece's width, as a fraction of the board's width. */
export const PIECE_W = 0.25;
/** The width range the server accepts (bot/core/markup_shape.py). */
export const PIECE_W_MIN = 0.005;
export const PIECE_W_MAX = 2;

/** What a press on a piece grabs. Pieces keep their shape, so there are no side handles. */
export type PieceHandle = "body" | "nw" | "ne" | "se" | "sw" | "rotate";
const CORNERS = ["nw", "ne", "se", "sw"] as const;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const round = (n: number, places: number) => Math.round(n * 10 ** places) / 10 ** places;

/** The handle (or the body) under a screen point; `view` maps board px to screen px. */
export function pieceHandleAt(
  m: MediaMark, boardW: number, boardH: number, view: ViewTransform, at: Point,
): PieceHandle | null {
  const h = handleAt(pieceToLayer(m, boardW, boardH), view, at);
  if (h === null) return null;
  // A side handle sits on the edge, so the press is on the piece: it moves it.
  if (h === "n" || h === "e" || h === "s" || h === "w") return "body";
  return h;
}

/** Where to draw the handles, in board px, for a board shown at `zoom` screen px per board px. */
export function pieceHandleSpots(
  m: MediaMark, boardW: number, boardH: number, zoom: number,
): Record<Exclude<PieceHandle, "body">, Point> {
  const hp = handlePoints(pieceToLayer(m, boardW, boardH), { scale: zoom, offset: { x: 0, y: 0 } });
  const toBoard = (p: Point) => ({ x: p.x / zoom, y: p.y / zoom });
  return {
    nw: toBoard(hp.nw), ne: toBoard(hp.ne), se: toBoard(hp.se), sw: toBoard(hp.sw), rotate: toBoard(hp.rotate),
  };
}

export type PieceGeometry = { points: [[number, number]]; w: number; rot: number };

/** The piece after dragging `handle` from `from` to `to` (board px), kept inside what the
 *  server accepts: centre within `limits` (the board as it is now, plus its margin), width in
 *  range, rotation in (-180, 180]. */
export function dragPiece(
  m: MediaMark, boardW: number, boardH: number, handle: PieceHandle, from: Point, to: Point, shift: boolean,
  limits: Limits = boardLimits(),
): PieceGeometry {
  const moved = layerToPiece(dragLayer(pieceToLayer(m, boardW, boardH), handle, from, to, { shift }), boardW, boardH);
  const [[x, y]] = moved.points;
  return {
    points: [[clamp(x, limits.x0, limits.x1), clamp(y, limits.y0, limits.y1)]],
    w: Math.min(PIECE_W_MAX, Math.max(PIECE_W_MIN, moved.w)),
    rot: normalizeDeg(moved.rot),
  };
}

/** The PATCH a finished drag makes: only what that handle changes, rounded as stored.
 *  Null when nothing changed (a press that never moved). */
export function piecePatch(m: MediaMark, handle: PieceHandle, g: PieceGeometry): MarkPatch | null {
  if (handle === "body") {
    const [[x, y]] = g.points;
    const [[ox, oy]] = m.shape.points;
    const p: [number, number] = [round(x, 4), round(y, 4)];
    return p[0] === ox && p[1] === oy ? null : { points: [p] };
  }
  if (handle === "rotate") {
    const rot = round(g.rot, 2);
    return rot === (m.shape.rot ?? 0) ? null : { piece: { rot } };
  }
  if ((CORNERS as readonly string[]).includes(handle)) {
    const w = round(g.w, 4);
    return w === m.shape.w ? null : { piece: { w } };
  }
  return null;
}

/** The side of a drawn handle, in screen px. */
export const HANDLE_SIDE = HANDLE_PX * 1.25;

type Box = { x: number; y: number; w: number; h: number };

/** Where the Lock / Remove bar goes, all in screen px relative to the frame's top-left.
 *  Centred under the piece's on-screen box; with no room below inside the frame it goes
 *  above; with room for neither (a piece as tall as the view) it is pinned inside the
 *  frame's bottom edge. Always clamped inside the frame horizontally.
 *
 *  `handle` is the middle of the rotate handle, when one is drawn. It stands off the piece's own
 *  top edge, so it points at the bar when the piece is upside down (bar below) or upright (bar
 *  above): the bar goes beyond it, and is pinned to the top edge if it would cover it at the
 *  bottom one. */
export function placePieceBar(
  box: Box, frame: { w: number; h: number }, bar: { w: number; h: number },
  handle: Point | null = null, gap = 10,
): { left: number; top: number; placement: "below" | "above" | "pinned" } {
  const left = Math.max(0, Math.min(frame.w - bar.w, box.x + box.w / 2 - bar.w / 2));
  const r = HANDLE_SIDE / 2;
  const below = Math.max(box.y + box.h, handle ? handle.y + r : -Infinity) + gap;
  if (below + bar.h <= frame.h) return { left, top: below, placement: "below" };
  const above = Math.min(box.y, handle ? handle.y - r : Infinity) - gap - bar.h;
  if (above >= 0) return { left, top: above, placement: "above" };
  const bottom = Math.max(0, frame.h - bar.h);
  const covers = handle !== null && handle.y + r > bottom && handle.y - r < bottom + bar.h
    && handle.x + r > left && handle.x - r < left + bar.w;
  return { left, top: covers ? 0 : bottom, placement: "pinned" };
}
