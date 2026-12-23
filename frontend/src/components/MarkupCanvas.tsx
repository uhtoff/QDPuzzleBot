import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ActionIcon, Box, Button, ColorSwatch, Group, Modal, Slider, Stack, Textarea, Tooltip } from "@mantine/core";
import { useElementSize, useMergedRef } from "@mantine/hooks";
import {
  IconArrowsMove, IconArrowUpRight, IconDeviceFloppy, IconEraser, IconHighlight, IconLine,
  IconPencil, IconStar, IconTextSize, IconArrowBackUp, IconBrandDiscord, IconPuzzle,
} from "@tabler/icons-react";
import { isStyledMark, type MarkKind, type MarkStyle, type MediaMark, type PostTarget, type StyledMark } from "../types";
import { useCreateMark, useDeleteMark, useMarkup, useMediaInfo, usePostImage, useUpdateMark } from "../api";
import {
  MARKUP_MARGIN, TEXT_DEFAULT_SIZE, TEXT_LINE_HEIGHT, isPanPress, isTypingTarget as isTypingEl, markHit, normPoint,
  topMarkAt, translatePoints,
} from "../lib/canvasMath";
import { StampGlyph } from "./StampGlyph";
import { STAMP_SYMBOLS, isStampSymbol, type StampSymbol } from "../lib/stamps";
import { cycleIndex } from "../lib/cycleIndex";
import { useSpaceHeld, useWheelPan, useWheelZoom } from "../hooks/useZoomPan";
import { encodeSnapshot, flattenMarkup, snapshotScale } from "../lib/markupSnapshot";
import { buildPostForm } from "../lib/postToDiscord";
import { isPendingMark, nextPendingId, type MarkPayload } from "../lib/markupCache";
import { notifyError, notifySuccess } from "../util";
import { PostToDiscordModal } from "./PostToDiscordModal";
import { pieceIsSolid } from "../lib/pieceAlpha";
import { MarkupPieces } from "./MarkupPieces";
import { PiecePicker } from "./PiecePicker";
import { PieceGroupBar, PieceSelection } from "./PieceSelection";
import {
  boardGrow, boardLimits, extentBox, fitZoom, holdMove, MARK_REACH, NO_GROW, normIn, sameGrow, type Grow,
} from "../lib/boardExtent";
import { samplePlainColour } from "../lib/boardColour";
import { usePieceEditor } from "../hooks/usePieceEditor";
import { usePieceUploads } from "../hooks/usePieceUploads";
import type { PickerImage } from "../lib/overlay/pickerImages";
import { loadPieceSources, releaseSource } from "../lib/overlay/load";

type Tool = "pen" | "line" | "arrow" | "highlighter" | "text" | "eraser" | "move" | "stamp" | null;

const COLOURS = ["#e03131", "#1971c2", "#2f9e44", "#f08c00", "#212529"];
const STAMP_COLOUR = "#212529";

/** Drop points closer together than this. A drag emits hundreds of pointer
 *  events per second; without thinning, one stroke would store thousands of
 *  points and the server would refuse it outright (MAX_POINTS). */
const MIN_STEP = 0.001;

/** Round stored coordinates. Four decimal places is sub-pixel on a 10000px
 *  image and keeps the JSON blob small. */
const round4 = (n: number) => Math.round(n * 10000) / 10000;

/** The size slider's own bounds. Named so the text mapping below cannot drift
 *  out of step with the control that feeds it. */
const WIDTH_MIN = 0.001;
const WIDTH_MAX = 0.01;

/** How far (screen px) from a mark's ink a press still grabs it with the Move
 *  tool. Divided by the zoom at use, because hit-tests run in image pixels. */
const MOVE_GRAB_PX = 8;

/** The slider drives stroke width AND text size, because it is the one "how
 *  big" control — but they are different quantities: 0.003 is a fine line,
 *  while a font 0.3% of the image's height is unreadable. Text was previously
 *  fixed at 0.04, so the range is anchored around that: half of it at the
 *  bottom of the slider, half again as large at the top. */
const TEXT_MIN = 0.02;
const TEXT_MAX = 0.06;

/** The eraser's radius, also driven by the size slider — it is the same "how
 *  big" control. As a fraction of the image's height, like text: the eraser is
 *  a circle on screen, so its reach cannot be measured in normalised units on a
 *  non-square image. The floor is well above the thinnest pen, because erasing
 *  is aiming at a stroke rather than drawing one and a hairline target is
 *  unusable. Halved on 2026-12-23: at 0.015 the smallest eraser was too big to take
 *  one stroke from between its neighbours. */
const ERASER_MIN = 0.0075;
const ERASER_MAX = 0.06;
/** Round a selected text or stamp mark (a selected stroke gets a dashed box in the SVG). */
const SELECTED_OUTLINE = "1.5px dashed var(--mantine-color-blue-5)";

/** Slider position → eraser radius as a fraction of the image's height. */
function eraserRadiusFor(width: number): number {
  const t = (width - WIDTH_MIN) / (WIDTH_MAX - WIDTH_MIN);
  return ERASER_MIN + Math.min(1, Math.max(0, t)) * (ERASER_MAX - ERASER_MIN);
}

/** Slider position → font size as a fraction of the image's height. */
function textSizeFor(width: number): number {
  const t = (width - WIDTH_MIN) / (WIDTH_MAX - WIDTH_MIN);
  return TEXT_MIN + Math.min(1, Math.max(0, t)) * (TEXT_MAX - TEXT_MIN);
}

/** True when the keystroke belongs to a text field rather than to the canvas —
 *  otherwise a digit typed into a text mark would swap tools mid-word, and Tab
 *  would recolour instead of indenting. */
/** The text-mark editor's own inset (px): its border and padding are set to
 *  these, and the box is offset by them, so typed text starts at the click. */
const EDITOR_PAD_X = 4;
const EDITOR_PAD_Y = 2;
const EDITOR_BORDER = 1;

function isTypingTarget(): boolean {
  const el = document.activeElement;
  return el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement
    || (el instanceof HTMLElement && el.isContentEditable);
}

function styleFor(tool: Tool, colour: string, width: number): Partial<MarkStyle> {
  // A highlighter is not a kind — it is a fat, low-opacity pen, and the server
  // stores exactly that.
  if (tool === "highlighter") return { colour, width: width * 4, opacity: 0.35 };
  return { colour, width, opacity: 1, arrow: tool === "arrow" };
}

function kindFor(tool: Tool): MarkKind {
  if (tool === "line" || tool === "arrow") return "line";
  if (tool === "text") return "text";
  return "pen";
}

/** The tool buttons, in toolbar order. One table so the number-key shortcut,
 *  the button and its tooltip cannot drift apart — the digit IS the position. */
const TOOLS: { tool: Exclude<Tool, null>; label: string; icon: ReactNode }[] = [
  { tool: "pen", label: "Pen", icon: <IconPencil size={14} /> },
  { tool: "line", label: "Line", icon: <IconLine size={14} /> },
  { tool: "arrow", label: "Arrow", icon: <IconArrowUpRight size={14} /> },
  { tool: "highlighter", label: "Highlight", icon: <IconHighlight size={14} /> },
  { tool: "text", label: "Text", icon: <IconTextSize size={14} /> },
  { tool: "eraser", label: "Erase", icon: <IconEraser size={14} /> },
  { tool: "move", label: "Move", icon: <IconArrowsMove size={14} /> },
  // After Move so the existing digit shortcuts keep their meaning.
  { tool: "stamp", label: "Stamp", icon: <IconStar size={14} /> },
];

/** Accessible names for the stamp picker, keyed by symbol. */
const STAMP_LABELS: Record<StampSymbol, string> = {
  "circle-white": "White circle", "circle-black": "Black circle", square: "Shaded cell",
  cross: "Cross", dot: "Dot", star: "Star", tick: "Tick",
};

/** A stamp is a touch larger than the text the same slider position gives. */
const STAMP_SIZE_FACTOR = 1.25;

type Props = {
  mediaId: number;
  alt: string;
  /** Called by the Save button. Marks are already stored as they are drawn;
   *  this commits any half-typed text box and hands control back to the
   *  surface that opened the canvas (the modal closes). */
  onSave?: () => void;
  /** When set, a "Post to Discord" button posts the marked-up image here. */
  postTarget?: PostTarget;
  /** Where that post lands, for the dialog ("the puzzle's channel"). */
  postDestination?: string;
  /** The pictures that can be added as jigsaw pieces. Only a surface that knows the
   *  puzzle passes it; without it there is no Add pieces. */
  pieceSources?: PickerImage[];
  /** The hunt the pictures belong to: with it, pieces can be added from the computer. */
  huntUid?: string;
  /** Told whether Escape is the editor's own just now (a piece selected, the piece
   *  picker open), so the surface around it does not close on that Escape. */
  onHoldEscape?: (held: boolean) => void;
};

export function MarkupCanvas({ mediaId, alt, onSave, postTarget, postDestination, pieceSources, huntUid, onHoldEscape }: Props) {
  const marks = useMarkup(mediaId);
  const createMark = useCreateMark(mediaId);
  const deleteMark = useDeleteMark(mediaId);
  const updateMark = useUpdateMark(mediaId);
  const postImage = usePostImage(mediaId);
  const caption = useMediaInfo(mediaId).data?.caption ?? undefined;
  const [postOpen, setPostOpen] = useState(false);
  /** The HTML text layer, read at post time for its computed font-family. */
  const textLayerRef = useRef<HTMLDivElement>(null);

  const [tool, setTool] = useState<Tool>("pen");
  const [stampSymbol, setStampSymbol] = useState<StampSymbol>("circle-white");
  const [colour, setColour] = useState(COLOURS[0]);
  /** Pick a tool. Stamp switches to black: logic-puzzle symbols are black on
   *  the page, so that is what you nearly always want (any colour still works). */
  const chooseTool = useCallback((t: Tool) => {
    setTool(t);
    if (t === "stamp") setColour(STAMP_COLOUR);
  }, []);
  const [width_, setWidth] = useState(0.003);
  const [stroke, setStroke] = useState<[number, number][]>([]);
  /** Where an in-progress text box sits. Two coordinate systems on purpose:
   *  x/y are normalised (what gets stored), px/py are frame-relative pixels
   *  (where the editor renders). The editor lives outside the transformed div,
   *  so a percentage of the frame would not track the image once it is panned
   *  or the image is letterboxed inside the frame. */
  const [textAt, setTextAt] =
    useState<null | { x: number; y: number; px: number; py: number }>(null);
  const [draftText, setDraftText] = useState("");
  /** The existing text mark the open editor is changing, if any. Null means the
   *  editor is creating a new mark. */
  const [editingId, setEditingId] = useState<number | null>(null);
  /** A mark mid-drag: its id, its points when the drag began, and the clamped
   *  offset it is previewed at. The preview is drawn from `from`, not from the
   *  cached points: once released, the cache already holds the moved points
   *  (the save is optimistic), and offsetting those again would draw the mark
   *  twice as far until the PATCH settles and the preview is cleared. */
  const [moving, setMoving] =
    useState<null | { id: number; from: [number, number][]; dx: number; dy: number }>(null);
  /** The live drag. A ref because pointer-up must read the latest offset, and
   *  the start point never needs to trigger a render. */
  const moveDrag = useRef<null | {
    id: number; start: [number, number]; points: [number, number][]; dx: number; dy: number;
  }>(null);
  /** Marks created in this session, newest last — undo pops from here. `id` is
   *  the pending id until the save returns, then the real one; `saved` settles
   *  to the real id, or null if the save failed. */
  const mine = useRef<{ id: number; saved: Promise<number | null> }[]>([]);
  /** The pending id of the stroke just released. Its live line stays drawn
   *  until that mark is in the cache, so there is no frame with neither. */
  const [strokeAwaits, setStrokeAwaits] = useState<number | null>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  /** The clipping viewport. Task 10 anchors zoom on it; declared here because
   *  the frame Box below already needs the ref. */
  const frameRef = useRef<HTMLDivElement>(null);
  /** The margin box, which carries the zoom/pan transform. */
  const marginRef = useRef<HTMLDivElement>(null);
  const drawing = useRef(false);
  /** Whether the eraser is being dragged, and which marks it has already taken
   *  during this drag — the circle sweeps over a mark for many pointer events,
   *  and firing a second DELETE for an id already gone would surface a 404 as
   *  an error toast. */
  const erasing = useRef(false);
  const erased = useRef<Set<number>>(new Set());
  /** The eraser cursor's position, in frame-local pixels. Null when the pointer
   *  is outside the frame or another tool is selected. */
  const [eraserAt, setEraserAt] = useState<null | { px: number; py: number }>(null);

  const [zoom, setZoom] = useState(1);
  /** Mirrors `zoom` so zoomAt can read it without a setState updater; see the
   *  purity note there. Kept in step by every writer of setZoom. */
  const zoomRef = useRef(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const panning = useRef<null | { sx: number; sy: number; ox: number; oy: number }>(null);
  /** The in-progress text editor, so pointer events inside it can be ignored by
   *  the frame's handlers rather than starting a new mark under the cursor. */
  const editorRef = useRef<HTMLDivElement>(null);
  /** The image's rendered size in CSS pixels, before the zoom transform.
   *  Text marks are HTML, so their font size has to be a real pixel value; the
   *  transform then scales them with everything else. */
  const { ref: imgSizeRef, width: imgW, height: imgH } = useElementSize();
  const imgBox = { w: imgW, h: imgH };
  const imgRefs = useMergedRef(imgRef, imgSizeRef);
  /** The frame's own rendered height. The frame flexes to fill whatever the
   *  surface gives it, but the image sits inside a shrink-wrapped div whose
   *  height is auto — so a percentage max-height on the <img> has nothing to
   *  resolve against. Measuring the frame gives it a real pixel cap. */
  const { ref: frameSizeRef, width: frameW, height: frameH } = useElementSize();
  /** The image is capped so that it PLUS its blank margin on both sides fits
   *  the frame at zoom 1. Until the frame is measured, fall back to the old
   *  caps (the margin then just overflows until the first measurement). */
  const marginScale = 1 + 2 * MARKUP_MARGIN;

  /** How far the board is drawn beyond the picture, to hold the pieces put past its edge
   *  (see boardExtent). It follows the saved marks, so it changes when a piece is dropped, not
   *  while it is dragged; the same object is kept while the numbers are the same. */
  const growNow = boardGrow(marks.data ?? [], imgW, imgH);
  const growRef = useRef<Grow>(NO_GROW);
  if (!sameGrow(growRef.current, growNow)) growRef.current = growNow;
  const grow = growRef.current;
  /** Where a mark may be put: the board as it is now plus its band. */
  const boardRange = useMemo(() => boardLimits(grow), [grow]);
  const boardRangeRef = useRef(boardRange);
  boardRangeRef.current = boardRange;
  /** The board's own colour when it is one flat colour: the grown part is drawn in it. */
  const [boardColour, setBoardColour] = useState<string | null>(null);
  /** The zoom at which the whole (grown) board fits: Fit goes here, and zooming out stops at half of it. */
  const fitZoomRef = useRef(1);
  fitZoomRef.current = fitZoom(grow, imgW, imgH, frameW, frameH);
  /** True from opening (and from Fit) until the user zooms or pans: while it is, the view is
   *  re-fitted when the frame or the picture is measured afresh. Never when the board grows. */
  const autoFit = useRef(true);

  /** Whether Ctrl is currently down, purely so the cursor advertises that a
   *  drag would pan. Window-level because the pointer may be nowhere near the
   *  frame when the key is pressed; the blur reset stops a held Ctrl sticking
   *  after an alt-tab. */
  const [ctrlHeld, setCtrlHeld] = useState(false);
  useEffect(() => {
    const sync = (e: KeyboardEvent) => setCtrlHeld(e.ctrlKey);
    const clear = () => setCtrlHeld(false);
    window.addEventListener("keydown", sync);
    window.addEventListener("keyup", sync);
    window.addEventListener("blur", clear);
    return () => {
      window.removeEventListener("keydown", sync);
      window.removeEventListener("keyup", sync);
      window.removeEventListener("blur", clear);
    };
  }, []);

  /** Zoom about an anchor in frame-local pixels, keeping whatever is under the
   *  anchor fixed. Same arithmetic as CanvasView.zoomAt. */
  const zoomAt = useCallback((factor: number, fx: number, fy: number) => {
    // The transform's origin is the margin box's own top-left, which the
    // frame's flex centring puts at (offsetLeft, offsetTop), not at the
    // frame's (0,0). Anchoring in frame pixels zoomed about a point that far
    // right of and below the cursor. offsetLeft/Top are untransformed layout.
    const ax = fx - (marginRef.current?.offsetLeft ?? 0);
    const ay = fy - (marginRef.current?.offsetTop ?? 0);
    // Both updaters must stay pure. Calling setPan from inside the setZoom
    // updater made that updater a side effect, and React invokes updaters twice
    // under StrictMode -- so the pan was queued twice and the second update
    // applied on top of the first, walking the image away from the anchor.
    // zoomRef carries the current zoom instead, leaving setPan a pure function
    // of the previous pan.
    const z = zoomRef.current;
    autoFit.current = false;
    const next = Math.min(8, Math.max(0.5 * fitZoomRef.current, z * factor));
    zoomRef.current = next;
    setZoom(next);
    setPan((p) => ({
      x: ax - ((ax - p.x) * next) / z,
      y: ay - ((ay - p.y) * next) / z,
    }));
  }, []);

  // Ctrl+wheel zooms about the cursor; the plain wheel pans (see useWheelPan).
  // The hook hands back a callback ref so attachment follows the element rather
  // than this component's mount — see useWheelZoom.
  const wheelRef = useWheelZoom(zoomAt);
  // Plain wheel pans, the same as in the overlay editor.
  const panBy = useCallback((dx: number, dy: number) => {
    autoFit.current = false;
    setPan((p) => ({ x: p.x - dx, y: p.y - dy }));
  }, []);
  const wheelPanRef = useWheelPan(panBy);
  const { spaceHeld, spaceRef } = useSpaceHeld();
  // Space is the pan key here: it must neither click a focused toolbar button
  // on keyup nor scroll the modal. Typing targets keep their own Space.
  // Only inside this editor (its toolbar and canvas, or with nothing focused):
  // dialogs opened over it (Post to Discord, Add pieces) are portalled out and
  // keep Space-activation of their own buttons.
  const rootRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const swallow = (e: KeyboardEvent) => {
      if (e.code !== "Space" || isTypingEl(e.target)) return;
      const t = e.target as Node | null;
      const inEditor = !t || t === document.body || t === document.documentElement
        || !!rootRef.current?.contains(t);
      if (inEditor) e.preventDefault();
    };
    window.addEventListener("keydown", swallow, true);
    window.addEventListener("keyup", swallow, true);
    return () => {
      window.removeEventListener("keydown", swallow, true);
      window.removeEventListener("keyup", swallow, true);
    };
  }, []);
  const frameRefs = useMergedRef(frameRef, frameSizeRef, wheelRef, wheelPanRef);

  // The buttons anchor on the viewport centre, not (0,0): zooming about a
  // corner walks the image away from whatever is being looked at.
  /** Show the whole board, grown part and margin included, centred. With nothing grown that is
   *  zoom 1 with no pan, as the layout itself centres the picture and its margin. */
  const fitView = useCallback(() => {
    autoFit.current = true;
    const g = growRef.current, z = fitZoomRef.current;
    const img = imgRef.current;
    const w = img?.offsetWidth ?? 0, h = img?.offsetHeight ?? 0;
    const box = extentBox(g, w, h);
    // In the margin box's own px the picture's top-left is at (w, h) x MARKUP_MARGIN, and the
    // frame's centre is that box's centre (it is flex-centred): keep the extent's centre there.
    const cx = w * MARKUP_MARGIN + box.x + box.w / 2, cy = h * MARKUP_MARGIN + box.y + box.h / 2;
    zoomRef.current = z;
    setZoom(z);
    setPan({ x: (w * marginScale) / 2 - z * cx, y: (h * marginScale) / 2 - z * cy });
  }, [marginScale]);
  // The opening view, and again whenever the frame or the picture is measured afresh while the
  // user has not moved it. Not when the board grows: a drop must not move the view.
  const marksLoaded = marks.data !== undefined;
  useEffect(() => {
    if (autoFit.current && marksLoaded && imgW > 0 && frameW > 0) fitView();
  }, [marksLoaded, imgW, imgH, frameW, frameH, fitView]);
  const zoomBy = (factor: number) => {
    const rect = frameRef.current?.getBoundingClientRect();
    zoomAt(factor, (rect?.width ?? 0) / 2, (rect?.height ?? 0) / 2);
  };

  /** Pointer position as normalised image coordinates, held inside the board as it is now
   *  plus its band. getBoundingClientRect already reflects any CSS transform, so this stays
   *  correct at every zoom. */
  const toNorm = useCallback((e: React.PointerEvent): [number, number] | null => {
    const rect = imgRef.current?.getBoundingClientRect();
    if (!rect) return null;
    return normIn(e.clientX, e.clientY, rect, boardRangeRef.current);
  }, []);

  /** Save a new mark. It is on screen at once (under a pending id) and saved
   *  in the background; a failed save takes it off again and says why. */
  const create = useCallback((mark: MarkPayload, style: Partial<MarkStyle>) => {
    const pendingId = nextPendingId();
    const entry = { id: pendingId, saved: Promise.resolve<number | null>(null) };
    entry.saved = createMark.mutateAsync({ mark, style, pendingId }).then(
      (saved) => { entry.id = saved.id; return saved.id; },
      (err) => {
        notifyError(err);
        mine.current = mine.current.filter((e) => e !== entry);
        return null;
      },
    );
    mine.current.push(entry);
    return { pendingId, saved: entry.saved };
  }, [createMark]);

  const [pickerOpen, setPickerOpen] = useState(false);
  const uploadPieces = usePieceUploads(huntUid ?? "");
  const [adding, setAdding] = useState(false);
  const [addProgress, setAddProgress] = useState<{ done: number; total: number } | null>(null);
  const pieces = usePieceEditor({
    marks: marks.data ?? [], imgRef, frameRef, boardW: imgBox.w, boardH: imgBox.h, create, updateMark, deleteMark,
    forget: (id) => { mine.current = mine.current.filter((e) => e.id !== id); },
    escapeTaken: pickerOpen, limits: boardRange,
  });
  /** The text layer's box, in fractions of the picture: how far it starts left of and above
   *  the picture, and its whole width and height (the grown board plus its band). */
  const textBox = {
    l: grow.l + MARKUP_MARGIN, t: grow.t + MARKUP_MARGIN,
    w: 1 + grow.l + grow.r + 2 * MARKUP_MARGIN, h: 1 + grow.t + grow.b + 2 * MARKUP_MARGIN,
  };
  const { deselect: deselectPiece } = pieces;
  const selectedMarkIds = useMemo(() => new Set(pieces.selection.map((m) => m.id)), [pieces.selection]);
  // A piece stays selected only while the Move tool is out.
  useEffect(() => { if (tool !== "move") deselectPiece(); }, [tool, deselectPiece]);
  const holdEscape = pieces.hasSelection || pickerOpen;
  useEffect(() => { onHoldEscape?.(holdEscape); }, [holdEscape, onHoldEscape]);
  useEffect(() => () => onHoldEscape?.(false), [onHoldEscape]);

  /** Returns the pending id the stroke is drawn under, or null if it was too
   *  short to be a mark. */
  const commitStroke = useCallback((points: [number, number][]) => {
    if (points.length < 2) return null;
    const rounded = points.map(([x, y]) => [round4(x), round4(y)]) as [number, number][];
    return create({ kind: kindFor(tool), points: rounded }, styleFor(tool, colour, width_)).pendingId;
  }, [create, tool, colour, width_]);

  // Before paint, so the released line and its cached copy never both vanish
  // for a frame (the cache is filled a few microtasks after pointer-up).
  useLayoutEffect(() => {
    if (strokeAwaits == null) return;
    if ((marks.data ?? []).some((m) => m.id === strokeAwaits)) {
      setStroke([]);
      setStrokeAwaits(null);
    }
  }, [marks.data, strokeAwaits]);

  /** Delete every mark the eraser circle currently covers. Called on pointer
   *  down and on every move while dragging, so the eraser sweeps rather than
   *  only picking off whatever is under the exact click. */
  const eraseAt = useCallback((e: React.PointerEvent) => {
    const at = toNorm(e);
    if (!at || !imgBox.w || !imgBox.h) return;
    const r = eraserRadiusFor(width_) * imgBox.h;
    const cx = at[0] * imgBox.w;
    const cy = at[1] * imgBox.h;
    for (const m of marks.data ?? []) {
      // A mark still saving has no id the server knows; the sweep takes it on
      // a later move, once the save lands.
      if (isPendingMark(m) || erased.current.has(m.id)) continue;
      if (!markHit(m, imgBox.w, imgBox.h, cx, cy, r)) continue;
      erased.current.add(m.id);
      // Erasing one of my own marks must also drop it from the undo stack.
      // Without this, Ctrl+Z later pops an id the server has already deleted:
      // the request 404s, the user gets an error toast, and the undo is spent
      // without undoing anything.
      mine.current = mine.current.filter((e) => e.id !== m.id);
      deleteMark.mutate(m.id, { onError: (err) => notifyError(err) });
    }
  }, [toNorm, imgBox.w, imgBox.h, width_, marks.data, deleteMark]);

  const onPointerDown = (e: React.PointerEvent) => {
    // A click inside the open text editor is the editor's own business. Without
    // this the frame would start a fresh mark under the cursor and move the
    // editor there mid-typing.
    if (editorRef.current?.contains(e.target as Node)) return;
    // Ctrl is the "move the image" modifier throughout: ctrl+wheel zooms,
    // ctrl+drag pans, whatever tool is selected. Saves a round trip to the Pan
    // button between every stroke.
    if (!tool || isPanPress(e, spaceRef.current)) {
      const rect = frameRef.current?.getBoundingClientRect();
      if (!rect) return;
      if (e.button === 1) e.preventDefault(); // no browser autoscroll
      autoFit.current = false;
      panning.current = { sx: e.clientX, sy: e.clientY, ox: pan.x, oy: pan.y };
      (e.target as Element).setPointerCapture?.(e.pointerId);
      return;
    }
    const at = toNorm(e);
    if (!at || !tool) return;
    if (tool === "eraser") {
      erasing.current = true;
      erased.current.clear();
      (e.target as Element).setPointerCapture?.(e.pointerId);
      eraseAt(e);
      return;
    }
    if (tool === "move") {
      // The selected piece's handles first: its rotate handle sits outside it.
      if (pieces.pressHandle(e)) return;
      // Move never creates a mark: a drag on empty space is a box that selects pieces.
      // Where the press really is, not held to the picture's own margin as `at` is: a piece
      // can sit well beyond it, on the part of the board that has grown.
      const rect = imgRef.current?.getBoundingClientRect();
      const hit = (rect && normPoint(e.clientX, e.clientY, rect, MARK_REACH)) ?? at;
      const m = topMarkAt((marks.data ?? []).filter((x) => !isPendingMark(x)), imgBox.w, imgBox.h,
        hit[0] * imgBox.w, hit[1] * imgBox.h, MOVE_GRAB_PX / zoom, pieceIsSolid);
      // Pieces, a Shift+click on anything, and a press on one of several selected marks.
      if (m && pieces.pressMark(e, m)) return;
      if (!m) { pieces.pressBoard(e); return; }
      pieces.deselect();
      moveDrag.current = { id: m.id, start: at, points: m.shape.points, dx: 0, dy: 0 };
      setMoving({ id: m.id, from: m.shape.points, dx: 0, dy: 0 });
      (e.target as Element).setPointerCapture?.(e.pointerId);
      return;
    }
    if (tool === "stamp") {
      // Same focus reasoning as the text tool below.
      e.preventDefault();
      create({
        kind: "stamp", points: [[round4(at[0]), round4(at[1])]],
        size: round4(textSizeFor(width_) * STAMP_SIZE_FACTOR), symbol: stampSymbol,
      }, styleFor(tool, colour, width_));
      return;
    }
    if (tool === "text") {
      // preventDefault is load-bearing, not tidiness. Without it the browser's
      // own mousedown default moves focus to the element under the cursor
      // AFTER React has mounted the autoFocused Textarea — the textarea blurs
      // immediately, onBlur commits an empty draft, and the editor vanishes the
      // instant it appears. That is why the text tool did nothing at all.
      e.preventDefault();
      const frame = frameRef.current?.getBoundingClientRect();
      setTextAt({
        x: at[0], y: at[1],
        px: e.clientX - (frame?.left ?? 0), py: e.clientY - (frame?.top ?? 0),
      });
      return;
    }
    drawing.current = true;
    (e.target as Element).setPointerCapture?.(e.pointerId);
    setStrokeAwaits(null);
    setStroke([at]);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    if (tool === "eraser") {
      const frame = frameRef.current?.getBoundingClientRect();
      setEraserAt({ px: e.clientX - (frame?.left ?? 0), py: e.clientY - (frame?.top ?? 0) });
      if (erasing.current) { eraseAt(e); return; }
    }
    if (pieces.move(e)) return;
    if (moveDrag.current) {
      const at = toNorm(e);
      if (!at) return;
      const d = moveDrag.current;
      [d.dx, d.dy] = holdMove(d.points, at[0] - d.start[0], at[1] - d.start[1], boardRange);
      setMoving({ id: d.id, from: d.points, dx: d.dx, dy: d.dy });
      return;
    }
    if (panning.current) {
      const p = panning.current;
      setPan({ x: p.ox + (e.clientX - p.sx), y: p.oy + (e.clientY - p.sy) });
      return;
    }
    if (!drawing.current) return;
    const at = toNorm(e);
    if (!at) return;
    setStroke((s) => {
      if (tool === "line" || tool === "arrow") return [s[0], at];
      // Shift straightens a pen or highlighter stroke: the mark collapses to
      // start-point → cursor for as long as the key is held, and releasing it
      // resumes freehand from there. Held for the whole drag, this stores a
      // two-point "pen" mark, which the validator already accepts.
      if (e.shiftKey) return [s[0], at];
      const last = s[s.length - 1];
      // Thin as we capture, not on commit: the in-progress path is re-rendered
      // on every move, so an unthinned stroke costs frames as well as bytes.
      if (last && Math.hypot(at[0] - last[0], at[1] - last[1]) < MIN_STEP) return s;
      return [...s, at];
    });
  };

  const onPointerUp = () => {
    erasing.current = false;
    if (panning.current) { panning.current = null; return; }
    if (pieces.release()) return;
    if (moveDrag.current) {
      const d = moveDrag.current;
      moveDrag.current = null;
      if (d.dx === 0 && d.dy === 0) { setMoving(null); return; }
      const points = translatePoints(d.points, d.dx, d.dy)
        .map(([x, y]) => [round4(x), round4(y)] as [number, number]);
      // Cleared on settle, not on release. The cache takes the new points
      // optimistically, but a few microtasks later; clearing now could paint
      // one frame of the mark back where it started.
      updateMark.mutate({ markId: d.id, points }, {
        onError: (err) => notifyError(err),
        onSettled: () => setMoving(null),
      });
      return;
    }
    if (!drawing.current) return;
    drawing.current = false;
    const pendingId = commitStroke(stroke);
    if (pendingId == null) setStroke([]);
    else setStrokeAwaits(pendingId);
  };

  // The browser reclaiming the pointer (alt-tab, a system gesture, the modal
  // losing the capture) must not leave a half-drawn stroke live: drop it
  // uncommitted rather than letting the next pointerdown extend it.
  const onPointerCancel = () => {
    panning.current = null;
    erasing.current = false;
    pieces.cancel();
    if (moveDrag.current) { moveDrag.current = null; setMoving(null); }
    if (drawing.current) {
      drawing.current = false;
      setStroke([]);
    }
  };

  const commitText = async () => {
    const body = draftText.trim();
    const at = textAt;
    const editing = editingId;
    setTextAt(null);
    setDraftText("");
    setEditingId(null);
    if (!at) return;
    if (editing != null) {
      const existing = (marks.data ?? []).find((m) => m.id === editing);
      if (!body) {
        // Clearing the text is how you delete a text mark from its editor; the
        // server refuses an empty text, so it goes through the delete path.
        mine.current = mine.current.filter((e) => e.id !== editing);
        deleteMark.mutate(editing, { onError: (err) => notifyError(err) });
      } else if (body !== (existing?.text ?? "").trim()) {
        updateMark.mutate({ markId: editing, text: body }, { onError: (err) => notifyError(err) });
      }
      return;
    }
    if (!body) return;
    // Awaited so openPost's dialog opens on a saved mark, not a pending one.
    await create({
      kind: "text", points: [[round4(at.x), round4(at.y)]], text: body,
      size: round4(textSize),
    }, styleFor("text", colour, width_)).saved;
  };

  /** Font size as a fraction of the image's height, from the size slider. */
  const textSize = textSizeFor(width_);

  const editingMark = editingId == null ? undefined : (marks.data ?? []).find((m) => m.id === editingId);

  /** A mark's points, shifted by the drag preview if it is the one being moved. */
  const pointsOf = (m: MediaMark): [number, number][] =>
    moving && moving.id === m.id ? translatePoints(moving.from, moving.dx, moving.dy)
      // Moved as one of a selected group: the group's preview.
      : pieces.live?.get(m.id)?.points ?? m.shape.points;

  /** Double-clicking a text mark (Move tool) opens its editor where a new one
   *  would open for a click on the mark's anchor, so the text does not jump. */
  const onDoubleClick = (e: React.MouseEvent) => {
    if (tool !== "move" || editorRef.current?.contains(e.target as Node)) return;
    const img = imgRef.current?.getBoundingClientRect();
    const frame = frameRef.current?.getBoundingClientRect();
    if (!img || !frame || !imgBox.w || !imgBox.h) return;
    const at = normIn(e.clientX, e.clientY, img, boardRange);
    if (!at) return;
    const texts = (marks.data ?? []).filter((m) => m.kind === "text" && !isPendingMark(m));
    const m = topMarkAt(texts, imgBox.w, imgBox.h, at[0] * imgBox.w, at[1] * imgBox.h, MOVE_GRAB_PX / zoom);
    if (!m) return;
    e.preventDefault();
    const [[x, y]] = m.shape.points;
    setEditingId(m.id);
    setDraftText(m.text ?? "");
    setTextAt({
      x, y,
      px: img.left + x * img.width - frame.left,
      py: img.top + y * img.height - frame.top,
    });
  };

  /** Opens the post dialog. Any half-typed text mark is committed first, so it
   *  is saved (commitText awaits the save) before rendering. */
  const openPost = async () => {
    await commitText();
    setPostOpen(true);
  };

  /** Render the image and its marks exactly as the editor shows them, then
   *  upload. Throws (the dialog shows it) on any failure. */
  const post = async (content: string) => {
    if (!postTarget) return;
    const img = imgRef.current;
    if (!img || !img.complete || !img.naturalWidth) {
      throw new Error("The image hasn't finished loading yet.");
    }
    const w = img.naturalWidth, h = img.naturalHeight;
    const fontFamily = textLayerRef.current
      ? getComputedStyle(textLayerRef.current).fontFamily : "sans-serif";
    const all = marks.data ?? [];
    const pieces = await loadPieceSources(all, w, snapshotScale(w, h));
    let canvas: HTMLCanvasElement;
    try {
      canvas = flattenMarkup(img, all, w, h, { fontFamily, scaleFor: snapshotScale, pieces });
    } finally {
      for (const src of pieces.values()) releaseSource(src);
    }
    const enc = await encodeSnapshot(canvas);
    if ("error" in enc) throw enc;
    await postImage.mutateAsync(buildPostForm(enc.blob, enc.ext, content, postTarget));
    notifySuccess(`Posted to ${postDestination ?? "Discord"}`);
  };

  const undo = useCallback(() => {
    // A mark still saving is undone once its save lands (it has no server id
    // to delete before then); one whose save failed is already gone.
    const last = mine.current.pop();
    if (!last) return;
    void last.saved.then((id) => {
      if (id != null) deleteMark.mutate(id, { onError: (e) => notifyError(e) });
    });
  }, [deleteMark]);

  // Keyboard: 1-8 pick a tool (in toolbar order), Ctrl/⌘+Z undoes the last mark
  // made in this session. Both are ignored while something is being typed into
  // — otherwise a "1" in a text mark would swap the tool mid-word, and undo has
  // to stay the browser's own text undo inside the editor.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTypingTarget()) return;
      if ((e.key === "f" || e.key === "F") && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        fitView();
        return;
      }
      const digit = Number(e.key);
      if (Number.isInteger(digit) && digit >= 1 && digit <= TOOLS.length
          && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        chooseTool(TOOLS[digit - 1].tool);
        return;
      }
      if (e.key !== "z" && e.key !== "Z") return;
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      e.preventDefault();
      undo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo, fitView]);

  /* Tab cycles the drawing colour, Shift+Tab goes back.
   *
   * Registered in the CAPTURE phase, and its own listener rather than a branch
   * of the handler above, because of what else wants Tab: this canvas lives in
   * a Mantine Modal, whose focus trap handles Tab on the way UP. A bubble-phase
   * listener would preventDefault too late to stop the trap having already
   * moved focus, so the colour would change AND a focus ring would wander the
   * toolbar. Capturing first, and stopping propagation, keeps Tab to one job.
   *
   * Taking Tab over is affordable here: the modal still closes on Escape, and
   * marks save as you draw, so Tab was never the way out. Inside a text mark
   * isTypingTarget() bows out and Tab means what it normally means. */
  useEffect(() => {
    const onTab = (e: KeyboardEvent) => {
      if (e.key !== "Tab" || e.ctrlKey || e.metaKey || e.altKey) return;
      if (isTypingTarget()) return;
      e.preventDefault();
      e.stopPropagation();
      // Functional update: `colour` is deliberately not a dep, so reading it
      // directly would pin the value captured when the effect last ran.
      setColour((prev) => COLOURS[
        cycleIndex(COLOURS.indexOf(prev), e.shiftKey ? -1 : 1, COLOURS.length)
      ]);
    };
    window.addEventListener("keydown", onTab, true);
    return () => window.removeEventListener("keydown", onTab, true);
  }, []);

  // No aspect ratio is computed and no dimensions are fetched: the <img> is
  // sized by max-width/max-height inside a shrink-wrapping div, so that div IS
  // the image's rectangle and the SVG overlay at inset:0 matches it exactly.
  // See Task 7 for why the server does not send dimensions.

  return (
    <Stack ref={rootRef} gap="xs" style={{ flex: 1, minHeight: 0 }}>
      <Group gap="xs">
        {TOOLS.map((t, i) => (
          <Tooltip key={t.tool} label={`${t.label} (${i + 1})`}>
            <Button size="xs" variant={tool === t.tool ? "filled" : "light"}
                    leftSection={t.icon}
                    onClick={() => chooseTool(t.tool)}>{t.label}</Button>
          </Tooltip>
        ))}
        {tool === "stamp" && (
          <Group gap={2}>
            {STAMP_SYMBOLS.map((s) => (
              <Tooltip key={s} label={STAMP_LABELS[s]}>
                <ActionIcon size="md" aria-label={STAMP_LABELS[s]} aria-pressed={s === stampSymbol}
                            variant={s === stampSymbol ? "filled" : "default"}
                            onClick={() => setStampSymbol(s)}>
                  <StampGlyph symbol={s} colour={colour} size={16} />
                </ActionIcon>
              </Tooltip>
            ))}
          </Group>
        )}
        <Tooltip label="Undo (Ctrl/⌘+Z)">
          <Button size="xs" variant="default" leftSection={<IconArrowBackUp size={14} />}
                  onClick={undo}>Undo</Button>
        </Tooltip>
        <Tooltip label="Pan (or hold Ctrl and drag)">
          <Button size="xs" variant={tool === null ? "filled" : "light"}
                  onClick={() => setTool(null)}>Pan</Button>
        </Tooltip>
        <Button size="xs" variant="default" onClick={() => zoomBy(1.4)}>+</Button>
        <Button size="xs" variant="default" onClick={() => zoomBy(1 / 1.4)}>−</Button>
        <Button size="xs" variant="default"
                onClick={fitView}>Fit (F)</Button>
        {/* withShadow alone was too subtle to answer "which colour am I drawing
            in?" at a glance, which is the question the toolbar exists to answer.
            The ring is the actual indicator; the shadow just lifts it. */}
        <Tooltip label="Tab / Shift+Tab to switch colour">
          <Group gap={4}>
            {COLOURS.map((c) => (
              <ColorSwatch key={c} color={c} size={18}
                           style={{ cursor: "pointer",
                                    outline: c === colour ? "2px solid var(--mantine-color-text)" : undefined,
                                    outlineOffset: 2 }}
                           onClick={() => setColour(c)}
                           withShadow={c === colour} />
            ))}
          </Group>
        </Tooltip>
        <Slider w={90} min={WIDTH_MIN} max={WIDTH_MAX} step={0.001} value={width_}
                onChange={setWidth} label={null} />
        {pieceSources && (
          <Tooltip label="Place other pictures on this one as jigsaw pieces">
            <Button size="xs" variant="light" leftSection={<IconPuzzle size={14} />}
                    onClick={() => setPickerOpen(true)}>
              Add pieces
            </Button>
          </Tooltip>
        )}
        {postTarget && (
          <Tooltip label="Post this image, with its marks, to Discord">
            <Button size="xs" variant="light" leftSection={<IconBrandDiscord size={14} />}
                    onClick={() => void openPost()}>
              Post to Discord
            </Button>
          </Tooltip>
        )}
        {onSave && (
          <Tooltip label="Marks are saved as you draw — this closes the image">
            <Button size="xs" leftSection={<IconDeviceFloppy size={14} />}
                    onClick={() => { void commitText(); onSave(); }}>
              Save
            </Button>
          </Tooltip>
        )}
      </Group>

      {/* Four nested boxes, and the nesting is load-bearing:
          - frame:  fixed viewport height, clips, owns the pointer handlers;
          - margin: carries the zoom/pan transform, and pads the image by
                    MARKUP_MARGIN of its own size on every side — the shaded
                    area marks may be drawn in, outside the picture;
          - fit:    shrink-wraps the image, so it IS the image's box (toNorm
                    measures this, and the SVG/text layers cover it — marks
                    beyond 0..1 draw outside it via overflow: visible);
          - img:    sized by max-width/max-height, NOT object-fit.

          object-fit: contain would letterbox INSIDE the element box, so
          getBoundingClientRect() would return the padded box and every stroke
          would land offset from the cursor by the letterbox. Sizing with
          max-width/max-height instead means the element box and the painted
          image are the same rectangle, which is what makes toNorm correct. */}
      <Box
        ref={frameRefs}
        data-markup-frame
        style={{ position: "relative", width: "100%", flex: 1, minHeight: 200,
                 overflow: "hidden", display: "flex",
                 alignItems: "center", justifyContent: "center",
                 touchAction: "none",
                 // The eraser draws its own circular cursor below, so the
                 // system cursor gets out of the way.
                 cursor: tool === null || ctrlHeld || spaceHeld
                   ? "grab" : tool === "eraser" ? "none"
                   : tool === "move" ? (moving || pieces.dragging ? "grabbing" : "grab") : "crosshair" }}
        onPointerDown={onPointerDown}
        onMouseDown={(e) => { if (e.button === 1) e.preventDefault(); }}
        // Never the browser's own drag: with a page selection lying over the board (a
        // double-click or a Shift+click leaves one), a press on it would drag a ghost of the
        // whole selection and cancel the piece or ink drag under the pointer.
        onDragStart={(e) => e.preventDefault()}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        onPointerLeave={() => setEraserAt(null)}
        onDoubleClick={onDoubleClick}
      >
       <div ref={marginRef}
            style={{ display: "inline-block", lineHeight: 0,
                     padding: `${imgH * MARKUP_MARGIN}px ${imgW * MARKUP_MARGIN}px`,
                     // Scheme-aware: the app follows the OS light/dark setting.
                     background: "light-dark(var(--mantine-color-gray-2), var(--mantine-color-dark-5))",
                     transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                     // Nothing on the board is text to select (see onDragStart above).
                     transformOrigin: "0 0", userSelect: "none" }}>
       {/* The page background behind the image itself, so a transparent PNG
           looks as it did before and its edge stays visible against the
           shaded margin. */}
       <div style={{ position: "relative", display: "inline-block", lineHeight: 0,
                     // A flat board's own colour, so no hairline of page shows where the
                     // picture's edge meets the part of the board that has grown.
                     background: boardColour ?? "var(--mantine-color-body)" }}>
        {/* The margin, out to wherever the board has grown: behind the picture (z-index -1 puts
            it under everything in flow here), reaching outside this box, which changes nothing
            in the layout, so a board that grows does not move what is on screen. */}
        <div data-board-margin style={{
          position: "absolute", zIndex: -1, pointerEvents: "none",
          left: `${-(grow.l + MARKUP_MARGIN) * 100}%`, right: `${-(grow.r + MARKUP_MARGIN) * 100}%`,
          top: `${-(grow.t + MARKUP_MARGIN) * 100}%`, bottom: `${-(grow.b + MARKUP_MARGIN) * 100}%`,
          background: "light-dark(var(--mantine-color-gray-2), var(--mantine-color-dark-5))",
          outline: "1px dashed light-dark(var(--mantine-color-gray-5), var(--mantine-color-dark-2))",
        }} />
        {/* The grown board itself, in a flat board's own colour. A photo has no one colour, so
            its extra room stays the margin's grey. */}
        {grow !== NO_GROW && boardColour && (
          <div data-board-grown style={{
            position: "absolute", zIndex: -1, pointerEvents: "none", background: boardColour,
            left: `${-grow.l * 100}%`, right: `${-grow.r * 100}%`,
            top: `${-grow.t * 100}%`, bottom: `${-grow.b * 100}%`,
          }} />
        )}
        <img ref={imgRefs} src={`/api/media/${mediaId}`} alt={alt} draggable={false}
             onLoad={(e) => setBoardColour(samplePlainColour(e.currentTarget))}
             style={{ display: "block",
                      maxWidth: frameW ? frameW / marginScale : "100%",
                      maxHeight: frameH ? frameH / marginScale : "70vh",
                      width: "auto", height: "auto", userSelect: "none" }} />

        {/* Jigsaw pieces: over the picture, under every other mark. */}
        <MarkupPieces marks={pieces.shown} boardW={imgBox.w} boardH={imgBox.h}
                      selectedIds={selectedMarkIds} />

        {/* Normalised coordinates go straight in — the same payoff the region
            overlay gets from viewBox="0 0 1 1". The parent shrink-wraps the
            image, so inset:0 is exactly the image's rectangle. */}
        <svg viewBox="0 0 1 1" preserveAspectRatio="none"
             style={{ position: "absolute", inset: 0, width: "100%", height: "100%",
                      pointerEvents: "none", overflow: "visible" }}>
          <defs>
            {COLOURS.map((c) => (
              <marker key={c} id={`arrow-${c.slice(1)}`} viewBox="0 0 10 10"
                      refX="8" refY="5" markerWidth="6" markerHeight="6"
                      orient="auto-start-reverse">
                <path d="M 0 0 L 10 5 L 0 10 z" fill={c} />
              </marker>
            ))}
          </defs>
          {(marks.data ?? []).filter((m): m is StyledMark => isStyledMark(m) && (m.kind === "pen" || m.kind === "line")).map((m) => (
            <MarkShape key={m.id} mark={m} points={pointsOf(m)} />
          ))}
          {/* A selected stroke: a dashed box round its points (text and stamps are outlined on
              their own elements below). */}
          {pieces.selection.filter((m) => m.kind === "pen" || m.kind === "line").map((m) => {
            const pts = pointsOf(m);
            const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
            const x = Math.min(...xs), y = Math.min(...ys);
            return (
              <rect key={`sel-${m.id}`} data-mark-selected={m.id} x={x} y={y}
                    width={Math.max(...xs) - x} height={Math.max(...ys) - y}
                    fill="none" stroke="var(--mantine-color-blue-5)" strokeWidth={1.5}
                    strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
            );
          })}
          {stroke.length > 1 && (
            <polyline points={stroke.map(([x, y]) => `${x},${y}`).join(" ")}
                      fill="none" stroke={colour}
                      strokeOpacity={tool === "highlighter" ? 0.35 : 1}
                      strokeWidth={tool === "highlighter" ? width_ * 4 : width_}
                      strokeLinecap="round" strokeLinejoin="round" />
          )}
        </svg>

        {/* Text marks are HTML, not SVG <text>. The overlay above is
            viewBox="0 0 1 1" with preserveAspectRatio="none", which scales x
            and y independently — fine for strokes, which are geometry that
            should follow the image, but it stretches glyphs by the image's
            aspect ratio. This layer sits in the same shrink-wrapped box, so it
            still lines up with the image and still scales with the zoom
            transform, while the type stays the shape it was drawn as. */}
        {/* The text layer spans the board as it is now PLUS its margin (negative insets are
            percentages of the image box), so a text mark wraps at the margin's
            right edge rather than the image's — one placed in the right margin
            would otherwise get a negative width and break after every word. */}
        <div ref={textLayerRef}
             style={{ position: "absolute", pointerEvents: "none",
                      left: `${-textBox.l * 100}%`, right: `${-(grow.r + MARKUP_MARGIN) * 100}%`,
                      top: `${-textBox.t * 100}%`, bottom: `${-(grow.b + MARKUP_MARGIN) * 100}%`,
                      lineHeight: TEXT_LINE_HEIGHT }}>
          {/* Text and stamps share this layer and are drawn in the order they
              were made (as the snapshot draws them), so a number typed after a
              circle sits on top of it. Stamps anchor on their CENTRE, text on
              its top-left. */}
          {(marks.data ?? []).filter((m): m is StyledMark => isStyledMark(m) && (
            (m.kind === "text" && m.id !== editingId)
            || (m.kind === "stamp" && isStampSymbol(m.shape.symbol)))).map((m) => {
            const [[x, y]] = pointsOf(m);
            if (m.kind === "stamp") {
              return (
                <div key={m.id} data-mark-selected={selectedMarkIds.has(m.id) ? m.id : undefined}
                     style={{
                       position: "absolute",
                       left: `${((x + textBox.l) / textBox.w) * 100}%`,
                       top: `${((y + textBox.t) / textBox.h) * 100}%`,
                       transform: "translate(-50%, -50%)", pointerEvents: "none",
                       outline: selectedMarkIds.has(m.id) ? SELECTED_OUTLINE : undefined,
                     }}>
                  <StampGlyph symbol={m.shape.symbol as StampSymbol} colour={m.style.colour}
                              opacity={m.style.opacity} size={(m.shape.size ?? 0) * imgBox.h} />
                </div>
              );
            }
            return (
              <div
                key={m.id}
                data-mark-selected={selectedMarkIds.has(m.id) ? m.id : undefined}
                style={{
                  position: "absolute",
                  left: `${((x + textBox.l) / textBox.w) * 100}%`,
                  top: `${((y + textBox.t) / textBox.h) * 100}%`,
                  // Font size is stored normalised against the image's height,
                  // so ink scales with the picture rather than the viewport.
                  fontSize: (m.shape.size ?? TEXT_DEFAULT_SIZE) * (imgBox.h || 0),
                  color: m.style.colour, opacity: m.style.opacity,
                  whiteSpace: "pre-wrap", userSelect: "none",
                  outline: selectedMarkIds.has(m.id) ? SELECTED_OUTLINE : undefined,
                  // Erasing text goes through the frame's circle hit-test too,
                  // so this layer stays transparent to the pointer.
                  pointerEvents: "none",
                }}
              >
                {m.text}
              </div>
            );
          })}
        </div>
        {tool === "move" && pieces.selected && imgBox.w > 0 && (
          <PieceSelection mark={pieces.selected} boardW={imgBox.w} boardH={imgBox.h} zoom={zoom}
                          imgRef={imgRef} frameRef={frameRef}
                          onToggleLock={pieces.toggleLock} onRemove={pieces.remove}
                          stack={pieces.stack} onSetZ={pieces.setZ} />
        )}
        {tool === "move" && (pieces.selection.length > 1 || (pieces.selection.length === 1 && !pieces.selected)) && imgBox.w > 0 && (
          <PieceGroupBar marks={pieces.selection} boardW={imgBox.w} boardH={imgBox.h} zoom={zoom}
                         imgRef={imgRef} frameRef={frameRef}
                         onToggleLock={pieces.toggleLock} onRemove={pieces.remove} />
        )}
        {/* The box being dragged on empty board to select pieces. */}
        {pieces.marqueeBox && (
          <div data-piece-marquee style={{
            position: "absolute", left: pieces.marqueeBox.x, top: pieces.marqueeBox.y,
            width: pieces.marqueeBox.w, height: pieces.marqueeBox.h, boxSizing: "border-box",
            border: `${1.5 / zoom}px dashed var(--mantine-color-blue-6)`,
            background: "color-mix(in srgb, var(--mantine-color-blue-5) 12%, transparent)",
            pointerEvents: "none", zIndex: 3,
          }} />
        )}
       </div>
       </div>

        {/* The eraser cursor. It sits outside the transformed div — like the
            text editor — so its position is frame-local pixels, but its size is
            multiplied by the zoom so the ring always circles exactly the area
            eraseAt will clear. */}
        {tool === "eraser" && eraserAt && imgBox.h > 0 && (
          <div style={{
            position: "absolute",
            left: eraserAt.px, top: eraserAt.py,
            width: eraserRadiusFor(width_) * imgBox.h * 2 * zoom,
            height: eraserRadiusFor(width_) * imgBox.h * 2 * zoom,
            transform: "translate(-50%, -50%)",
            border: "1px solid rgba(0,0,0,0.65)",
            boxShadow: "0 0 0 1px rgba(255,255,255,0.65)",
            borderRadius: "50%", pointerEvents: "none", zIndex: 4,
          }} />
        )}

        {textAt && (
          // The saved mark's top-left is the click point, so the box is pulled up
          // and left by its own border + padding: the first letter typed sits
          // exactly where the mark will be drawn, instead of jumping on save.
          <Box ref={editorRef}
               style={{ position: "absolute",
                        left: textAt.px - EDITOR_PAD_X - EDITOR_BORDER,
                        top: textAt.py - EDITOR_PAD_Y - EDITOR_BORDER,
                        width: 220, zIndex: 5 }}>
            {/* The editor previews the size the mark will actually be: the
                image's rendered height times the chosen fraction, times the
                zoom (the editor sits outside the transformed div, so it does
                not inherit the scale). Floored at 11px so a small setting on a
                zoomed-out image is still typeable. */}
            {/* data-mantine-stop-propagation: Escape cancels the text mark, not the
                whole mark-up view (whose Escape listener runs first, in capture). */}
            <Textarea autoFocus autosize minRows={1} maxRows={4} value={draftText}
                      data-mantine-stop-propagation="true"
                      styles={{ input: {
                        fontSize: Math.max(11, (editingMark?.shape.size ?? textSize) * (imgBox.h || 0) * zoom),
                        color: editingMark?.style.colour,
                        lineHeight: TEXT_LINE_HEIGHT,
                        padding: `${EDITOR_PAD_Y}px ${EDITOR_PAD_X}px`,
                        borderWidth: EDITOR_BORDER,
                        minHeight: 0,
                      } }}
                      onChange={(e) => setDraftText(e.currentTarget.value)}
                      onKeyDown={(e) => {
                        // Matches EvidencePanel's multi-line notes: Enter breaks
                        // the line, mod+Enter commits, Escape cancels.
                        if (e.key === "Escape") { setTextAt(null); setDraftText(""); setEditingId(null); }
                        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void commitText();
                      }}
                      onBlur={() => void commitText()}
                      placeholder="Text, then Ctrl/⌘+Enter" />
          </Box>
        )}
      </Box>

      {pieceSources && (
        <Modal opened={pickerOpen} onClose={() => { if (!adding) setPickerOpen(false); }} title="Add pieces" size="xl"
               closeOnClickOutside={!adding} closeOnEscape={!adding} withCloseButton={!adding}>
          <PiecePicker images={pieceSources} onCancel={() => setPickerOpen(false)}
                       fromComputer={huntUid != null} busy={adding} progress={addProgress}
                       onAdd={(chosen, files, same) => {
                         if (files.length === 0) { setPickerOpen(false); void pieces.addPieces(chosen, [], same); return; }
                         // Files go up first, with the picker held open; then everything is placed together.
                         setAdding(true);
                         void uploadPieces(files, (done, total) => setAddProgress({ done, total }))
                           .then((uploaded) => pieces.addPieces(chosen, uploaded, same))
                           .catch((err) => notifyError(err))
                           .finally(() => { setAdding(false); setAddProgress(null); setPickerOpen(false); });
                       }} />
        </Modal>
      )}

      {postTarget && (
        <PostToDiscordModal
          opened={postOpen}
          destination={postDestination ?? "the channel"}
          onClose={() => setPostOpen(false)}
          onPost={post}
          initialContent={caption}
        />
      )}
    </Stack>
  );
}

function MarkShape({ mark, points }: { mark: StyledMark; points: [number, number][] }) {
  const { colour, width, opacity, arrow } = mark.style;
  // Erasing is hit-tested geometrically by the frame (polylineHitsCircle), not
  // by the browser against the painted stroke: the eraser is an area, and a
  // hairline pen was almost impossible to click on.
  const hit = { pointerEvents: "none" as const };
  // Text and stamp marks never reach here — they render in the HTML layer, because this
  // SVG's preserveAspectRatio="none" would stretch glyphs by the image's
  // aspect ratio. The caller passes only pen and line marks.
  return (
    <polyline
      points={points.map(([x, y]) => `${x},${y}`).join(" ")}
      fill="none" stroke={colour} strokeOpacity={opacity} strokeWidth={width}
      strokeLinecap="round" strokeLinejoin="round"
      markerEnd={arrow ? `url(#arrow-${colour.slice(1)})` : undefined}
      style={hit}
    />
  );
}
