/** Logic-puzzle stamp symbols, defined ONCE as data so the editor (inline SVG)
 *  and the snapshot (canvas) cannot drift apart. Each glyph is a list of
 *  primitives in a 0..100 box centred on (50, 50); a renderer scales that box
 *  to the stamp's side. */

/** MUST match STAMP_SYMBOLS in bot/core/markup_shape.py. */
export const STAMP_SYMBOLS = [
  "circle-white", "circle-black", "square", "cross", "dot", "star", "tick",
] as const;
export type StampSymbol = (typeof STAMP_SYMBOLS)[number];

/** "colour" means the mark's own colour, resolved at draw time. */
export type Paint = string | "colour";

export type Primitive =
  | { t: "circle"; cx: number; cy: number; r: number; fill?: Paint; stroke?: Paint; width?: number }
  | { t: "rect"; x: number; y: number; w: number; h: number; fill?: Paint; stroke?: Paint; width?: number }
  | { t: "poly"; points: [number, number][]; closed: boolean; fill?: Paint; stroke?: Paint; width?: number };

/** Closed five-pointed star, first point straight up, alternating outer/inner. */
function starPoints(outer: number, inner: number): [number, number][] {
  const pts: [number, number][] = [];
  for (let i = 0; i < 10; i++) {
    const r = i % 2 === 0 ? outer : inner;
    const a = -Math.PI / 2 + (i * Math.PI) / 5;
    pts.push([50 + r * Math.cos(a), 50 + r * Math.sin(a)]);
  }
  return pts;
}

// White and black circles share radius and ring width on purpose: swapping one
// for the other must not change the size on the board.
export const STAMP_GEOMETRY: Record<StampSymbol, Primitive[]> = {
  // Unfilled, so a number written on the image (or typed after it) shows
  // through: the ring is what marks a Masyu white circle.
  "circle-white": [{ t: "circle", cx: 50, cy: 50, r: 42, stroke: "colour", width: 8 }],
  "circle-black": [{ t: "circle", cx: 50, cy: 50, r: 42, fill: "#000000", stroke: "colour", width: 8 }],
  square: [{ t: "rect", x: 6, y: 6, w: 88, h: 88, fill: "colour" }],
  cross: [
    { t: "poly", points: [[14, 14], [86, 86]], closed: false, stroke: "colour", width: 12 },
    { t: "poly", points: [[86, 14], [14, 86]], closed: false, stroke: "colour", width: 12 },
  ],
  dot: [{ t: "circle", cx: 50, cy: 50, r: 14, fill: "colour" }],
  star: [{ t: "poly", points: starPoints(46, 19), closed: true, fill: "colour" }],
  tick: [{ t: "poly", points: [[14, 52], [40, 78], [88, 22]], closed: false, stroke: "colour", width: 12 }],
};

export const resolvePaint = (p: Paint | undefined, colour: string): string | undefined =>
  p === "colour" ? colour : p;

export function isStampSymbol(s: unknown): s is StampSymbol {
  return typeof s === "string" && (STAMP_SYMBOLS as readonly string[]).includes(s);
}
