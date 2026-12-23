/** Draws an image and its mark-up onto a 2D canvas so the result matches what
 *  MarkupCanvas shows on screen. Pure: it only talks to the context it is
 *  handed, so it is testable without a DOM (encodeSnapshot is the one
 *  exception and takes a real canvas). */
import { isStyledMark, type MediaMark, type StyledMark } from "../types";
import { MARKUP_MARGIN, TEXT_DEFAULT_SIZE, TEXT_LINE_HEIGHT } from "./canvasMath";
import { samplePlainColour } from "./boardColour";
import { boardGrow } from "./boardExtent";
import { layerCorners } from "./overlay/geometry";
import { pieceToLayer, piecesUnder } from "./pieces";
import { STAMP_GEOMETRY, isStampSymbol, resolvePaint } from "./stamps";

export type SnapshotCtx = Pick<
  CanvasRenderingContext2D,
  | "drawImage" | "save" | "restore" | "scale" | "translate" | "rotate"
  | "beginPath" | "moveTo" | "lineTo" | "closePath" | "arc" | "rect" | "stroke" | "fill" | "fillText" | "fillRect"
  | "measureText" | "fillStyle" | "strokeStyle" | "lineWidth" | "lineCap" | "lineJoin"
  | "globalAlpha" | "font" | "textBaseline" | "textAlign"
>;

/** Longest side a snapshot may have, in pixels. */
const MAX_SIDE = 4096;
/** Largest PNG we try to upload (Discord's attachment limit headroom). */
const MAX_PNG_BYTES = 9 * 1024 * 1024;

/** The arrowhead is the editor's SVG <marker>: viewBox 0 0 10 10, refX 8,
 *  refY 5, markerWidth/Height 6, markerUnits = strokeWidth, so it is drawn
 *  at 6/10 of the stroke width per marker unit. MUST match MarkupCanvas. */
const ARROW_REF_X = 8;
const ARROW_REF_Y = 5;
const ARROW_SCALE = 6 / 10;
const ARROW_PATH: [number, number][] = [[0, 0], [10, 5], [0, 10]];
/** Furthest an arrowhead reaches from the line's end, in stroke widths. */
const ARROW_REACH = 6;

type TextOpts = { rightEdge: number; fontFamily: string; lineHeight: number };

/** Scale that keeps the longest side within 4096px.
 *
 *  Intended use (Task 7): compute `b = snapshotBounds(...)` at natural size,
 *  size the canvas to `b.w*s` x `b.h*s` with `s = snapshotScale(b.w, b.h)`, then
 *  `ctx.scale(s, s); ctx.translate(-b.x, -b.y)` and call drawMarkup with the
 *  NATURAL imgW/imgH. */
export function snapshotScale(w: number, h: number): number {
  return Math.min(1, MAX_SIDE / Math.max(w, h));
}

export function wrapLines(
  ctx: Pick<CanvasRenderingContext2D, "measureText">,
  text: string,
  maxWidth: number,
): string[] {
  const out: string[] = [];
  for (const para of text.split("\n")) {
    let line = "";
    for (const word of para.split(" ")) {
      const next = line === "" ? word : `${line} ${word}`;
      if (line !== "" && ctx.measureText(next).width > maxWidth) {
        out.push(line);
        line = word;
      } else {
        line = next;
      }
    }
    out.push(line);
  }
  return out;
}

/** Sets ctx.font and wraps a text mark: the one place both bounds and drawing
 *  decide font size and line breaks. */
function layoutText(
  ctx: Pick<CanvasRenderingContext2D, "measureText" | "font">,
  m: MediaMark, imgW: number, imgH: number, opts: TextOpts,
): { fs: number; lines: string[] } {
  const [x] = m.shape.points[0];
  const fs = (m.shape.size ?? TEXT_DEFAULT_SIZE) * imgH;
  ctx.font = `${fs}px ${opts.fontFamily}`;
  return { fs, lines: wrapLines(ctx, m.text ?? "", (opts.rightEdge - x) * imgW) };
}

/** The image rect united with every mark's extent, in image pixels, rounded
 *  out. Strokes are padded by half their width (an arrow by its head's reach);
 *  text by its box measured and wrapped exactly as drawMarkup draws it. */
export function snapshotBounds(
  ctx: Pick<CanvasRenderingContext2D, "measureText" | "font">,
  marks: MediaMark[],
  imgW: number,
  imgH: number,
  opts: TextOpts,
  pieces?: Map<number, CanvasImageSource>,
): { x: number; y: number; w: number; h: number } {
  let minX = 0, minY = 0, maxX = imgW, maxY = imgH;
  const grow = (x0: number, y0: number, x1: number, y1: number) => {
    minX = Math.min(minX, x0); minY = Math.min(minY, y0);
    maxX = Math.max(maxX, x1); maxY = Math.max(maxY, y1);
  };
  for (const m of marks) {
    if (!isStyledMark(m)) {
      // A piece reaching into the margin grows the export by its rotated rect.
      // With a pieces map, one whose source didn't load is not drawn, so it
      // must not leave an empty margin behind.
      if (pieces && !(m.shape.media != null && pieces.has(m.shape.media))) continue;
      for (const c of layerCorners(pieceToLayer(m, imgW, imgH))) grow(c.x, c.y, c.x, c.y);
      continue;
    }
    if (m.kind === "text") {
      const [x, y] = m.shape.points[0];
      const { fs, lines } = layoutText(ctx, m, imgW, imgH, opts);
      const w = Math.max(...lines.map((l) => ctx.measureText(l).width), 0);
      grow(x * imgW, y * imgH, x * imgW + w, y * imgH + fs * opts.lineHeight * lines.length);
    } else if (m.kind === "stamp") {
      const [x, y] = m.shape.points[0];
      const half = (m.shape.size ?? 0) * imgH / 2;
      grow(x * imgW - half, y * imgH - half, x * imgW + half, y * imgH + half);
    } else {
      const pad = (m.style.arrow ? ARROW_REACH : 0.5) * m.style.width;
      for (const [x, y] of m.shape.points) {
        grow((x - pad) * imgW, (y - pad) * imgH, (x + pad) * imgW, (y + pad) * imgH);
      }
    }
  }
  // Snap float noise (-105.00000000000001) before rounding out.
  const snap = (v: number) => Math.round(v * 1e6) / 1e6;
  const x = Math.floor(snap(minX)), y = Math.floor(snap(minY));
  return { x, y, w: Math.ceil(snap(maxX)) - x, h: Math.ceil(snap(maxY)) - y };
}

/** A piece: its source image centred on the piece's point, turned by rot,
 *  in board pixels. A piece whose source did not load is skipped. */
function drawPiece(
  ctx: SnapshotCtx, m: MediaMark, imgW: number, imgH: number,
  sources: Map<number, CanvasImageSource>,
): void {
  const src = m.shape.media == null ? undefined : sources.get(m.shape.media);
  if (!src) return;
  const [[x, y]] = m.shape.points;
  const w = (m.shape.w ?? 0) * imgW;
  const h = w * (m.shape.ar ?? 1);
  ctx.save();
  ctx.translate(x * imgW, y * imgH);
  ctx.rotate(((m.shape.rot ?? 0) * Math.PI) / 180);
  ctx.drawImage(src, -w / 2, -h / 2, w, h);
  ctx.restore();
}

function drawStroke(ctx: SnapshotCtx, m: StyledMark): void {
  const pts = m.shape.points;
  if (pts.length < 2) return; // the editor's polyline draws nothing for one point
  const { colour, width, opacity, arrow } = m.style;
  ctx.save();
  ctx.globalAlpha = opacity;
  ctx.strokeStyle = colour;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.stroke();
  if (arrow) {
    // Direction of the last non-degenerate segment, in normalised space (the
    // SVG orients the marker before its non-uniform scale).
    const [ex, ey] = pts[pts.length - 1];
    let angle = 0;
    for (let i = pts.length - 2; i >= 0; i--) {
      const dx = ex - pts[i][0], dy = ey - pts[i][1];
      if (dx !== 0 || dy !== 0) { angle = Math.atan2(dy, dx); break; }
    }
    ctx.globalAlpha = 1; // marker content is not affected by strokeOpacity
    ctx.fillStyle = colour;
    ctx.translate(ex, ey);
    ctx.rotate(angle);
    ctx.scale(width * ARROW_SCALE, width * ARROW_SCALE);
    ctx.translate(-ARROW_REF_X, -ARROW_REF_Y);
    ctx.beginPath();
    ctx.moveTo(ARROW_PATH[0][0], ARROW_PATH[0][1]);
    ctx.lineTo(ARROW_PATH[1][0], ARROW_PATH[1][1]);
    ctx.lineTo(ARROW_PATH[2][0], ARROW_PATH[2][1]);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
}

function drawText(
  ctx: SnapshotCtx, m: StyledMark, imgW: number, imgH: number, opts: TextOpts,
): void {
  const [x, y] = m.shape.points[0];
  ctx.save();
  ctx.globalAlpha = m.style.opacity;
  ctx.fillStyle = m.style.colour;
  const { fs, lines } = layoutText(ctx, m, imgW, imgH, opts);
  ctx.textBaseline = "middle"; // the CSS line box centres the glyphs
  ctx.textAlign = "left";
  const lh = fs * opts.lineHeight;
  lines.forEach((line, i) => ctx.fillText(line, x * imgW, y * imgH + lh * (i + 0.5)));
  ctx.restore();
}

/** A stamp: the shared 0..100 glyph, scaled to a square of side size*imgH
 *  centred on its point. Drawn in pixel space, so it is not stretched on a
 *  non-square image (the editor's HTML layer does the same). */
function drawStamp(ctx: SnapshotCtx, m: StyledMark, imgW: number, imgH: number): void {
  const symbol = m.shape.symbol;
  if (!isStampSymbol(symbol) || m.shape.points.length < 1) return;
  const [x, y] = m.shape.points[0];
  const side = (m.shape.size ?? 0) * imgH;
  if (side <= 0) return;
  ctx.save();
  ctx.globalAlpha = m.style.opacity;
  ctx.translate(x * imgW - side / 2, y * imgH - side / 2);
  ctx.scale(side / 100, side / 100);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const p of STAMP_GEOMETRY[symbol]) {
    ctx.beginPath();
    if (p.t === "circle") { ctx.arc(p.cx, p.cy, p.r, 0, Math.PI * 2); }
    else if (p.t === "rect") { ctx.rect(p.x, p.y, p.w, p.h); }
    else {
      p.points.forEach(([px, py], i) => (i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)));
      if (p.closed) ctx.closePath();
    }
    const fill = resolvePaint(p.fill, m.style.colour);
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    const stroke = resolvePaint(p.stroke, m.style.colour);
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = p.width ?? 0; ctx.stroke(); }
  }
  ctx.restore();
}

/** Draw `img` at (0,0,imgW,imgH), then pieces (stacking order, only those with a
 *  source in `pieces`), then all strokes, then all text and stamps. Strokes are
 *  drawn in normalised space under scale(imgW, imgH), exactly as the editor's
 *  viewBox="0 0 1 1" preserveAspectRatio="none" SVG scales them, so stroke
 *  thickness is non-uniform on a non-square image. `rightEdge` is the right
 *  edge of the box text wraps against, in image-normalised units.
 *
 *  Layering matches the editor: the SVG strokes are all painted first (stored
 *  order), then the HTML text layer on top (stored order).
 *
 *  Task 7 use: pass the NATURAL imgW/imgH, after `ctx.scale(s, s);
 *  ctx.translate(-b.x, -b.y)` where b = snapshotBounds(...) and
 *  s = snapshotScale(b.w, b.h). */
export function drawMarkup(
  ctx: SnapshotCtx,
  img: CanvasImageSource,
  marks: MediaMark[],
  imgW: number,
  imgH: number,
  opts: TextOpts,
  pieces?: Map<number, CanvasImageSource>,
): void {
  ctx.drawImage(img, 0, 0, imgW, imgH);
  if (pieces) for (const m of piecesUnder(marks)) drawPiece(ctx, m, imgW, imgH, pieces);
  ctx.save();
  ctx.scale(imgW, imgH);
  for (const m of marks) if (isStyledMark(m) && m.kind !== "text" && m.kind !== "stamp") drawStroke(ctx, m);
  ctx.restore();
  // Text and stamps share the editor's HTML layer, so they interleave in stored order.
  for (const m of marks) {
    if (!isStyledMark(m)) continue;
    if (m.kind === "text") drawText(ctx, m, imgW, imgH, opts);
    else if (m.kind === "stamp") drawStamp(ctx, m, imgW, imgH);
  }
}

export type FlattenOpts = {
  fontFamily: string;
  /** Scale applied to the natural-size bounds (snapshotScale caps the longest side). */
  scaleFor: (w: number, h: number) => number;
  /** Decoded piece sources by media id; a piece with no entry is not drawn. */
  pieces?: Map<number, CanvasImageSource>;
  /** A flat board's own colour: everything outside the picture (where pieces or notes reach
   *  past its edge) is painted in it, so the grown board is one board. Without it that area
   *  is left clear. */
  fill?: string | null;
};

/** Pure core of flattenMarkup: canvas creation is injected so it runs without
 *  a DOM. `measureCtx` measures text at natural size; `makeCanvas` returns a
 *  canvas of the given size plus its 2D context (null if unavailable). */
export function flattenInto<C>(
  makeCanvas: (w: number, h: number) => { canvas: C; ctx: SnapshotCtx | null },
  measureCtx: Pick<CanvasRenderingContext2D, "measureText" | "font"> | null,
  img: CanvasImageSource,
  marks: MediaMark[],
  imgW: number,
  imgH: number,
  opts: FlattenOpts,
): C {
  const textOpts: TextOpts = {
    // Text wraps where it does in the editor: at the right edge of the band round the board,
    // however far the board has grown.
    rightEdge: 1 + boardGrow(marks, imgW, imgH).r + MARKUP_MARGIN,
    lineHeight: TEXT_LINE_HEIGHT,
    fontFamily: opts.fontFamily,
  };
  if (!measureCtx) throw new Error("Canvas isn't available in this browser.");
  const b = snapshotBounds(measureCtx, marks, imgW, imgH, textOpts, opts.pieces);
  const s = opts.scaleFor(b.w, b.h);
  const { canvas, ctx } = makeCanvas(Math.ceil(b.w * s), Math.ceil(b.h * s));
  if (!ctx) throw new Error("Canvas isn't available in this browser.");
  ctx.scale(s, s);
  ctx.translate(-b.x, -b.y);
  if (opts.fill && (b.x < 0 || b.y < 0 || b.w > imgW || b.h > imgH)) {
    ctx.fillStyle = opts.fill;
    ctx.fillRect(b.x, b.y, b.w, b.h);
  }
  drawMarkup(ctx, img, marks, imgW, imgH, textOpts, opts.pieces);
  return canvas;
}

/** Renders `img` and its marks (margin notes included) onto a fresh canvas,
 *  at natural size times `opts.scaleFor`. Throws if canvas is unavailable. A picture that is
 *  one flat colour (a jigsaw board) is extended in that colour unless `opts.fill` says otherwise. */
export function flattenMarkup(
  img: CanvasImageSource,
  marks: MediaMark[],
  imgW: number,
  imgH: number,
  opts: FlattenOpts,
): HTMLCanvasElement {
  return flattenInto(
    (w, h) => {
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      return { canvas, ctx: canvas.getContext("2d") };
    },
    document.createElement("canvas").getContext("2d"),
    img, marks, imgW, imgH, opts.fill !== undefined ? opts : { ...opts, fill: samplePlainColour(img) },
  );
}

function toBlob(canvas: HTMLCanvasElement, type: string, q?: number): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, type, q));
}

/** PNG if it fits under 9 MiB, else JPEG (0.9) flattened onto white, else an error. */
export async function encodeSnapshot(
  canvas: HTMLCanvasElement,
): Promise<{ blob: Blob; ext: "png" | "jpg" } | { error: "too_large" }> {
  const png = await toBlob(canvas, "image/png");
  if (png && png.size <= MAX_PNG_BYTES) return { blob: png, ext: "png" };
  const flat = document.createElement("canvas");
  flat.width = canvas.width;
  flat.height = canvas.height;
  const fctx = flat.getContext("2d");
  if (!fctx) return { error: "too_large" };
  fctx.fillStyle = "#fff";
  fctx.fillRect(0, 0, flat.width, flat.height);
  fctx.drawImage(canvas, 0, 0);
  const jpg = await toBlob(flat, "image/jpeg", 0.9);
  if (jpg && jpg.size <= MAX_PNG_BYTES) return { blob: jpg, ext: "jpg" };
  return { error: "too_large" };
}
