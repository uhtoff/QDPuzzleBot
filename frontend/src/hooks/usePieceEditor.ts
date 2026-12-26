/** The mark-up editor's jigsaw pieces: adding them, selecting one with the Move
 *  tool, dragging its body, corners or rotate handle, locking and removing.
 *  Kept out of MarkupCanvas, which calls in from its pointer handlers.
 *
 *  Several things can be selected, pieces and ink, text and stamps alike (Shift+click adds or
 *  takes out one; a box dragged on empty board takes everything it touches). A group moves
 *  together from any of its members, and its bar locks or unlocks its pieces and removes them
 *  all; the handles and stacking are for one piece only.
 *
 *  Drags save once, on release, optimistically (as moving ink does); a refused
 *  save (a 409 for a piece someone has locked meanwhile) snaps it back with a
 *  toast. Created pieces join the editor's undo stack; moves, resizes, turns and
 *  locks are not undone, as moves of other marks are not. */
import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { isTypingTarget, type ViewTransform } from "../lib/canvasMath";
import {
  dragPiece, pieceHandleAt, piecePatch, type PieceGeometry, type PieceHandle,
} from "../lib/pieceEdit";
import { naturalSize } from "../lib/jigsawBoard";
import { newPieceZs, type StackPlan, zBackward, zForward, zToBack, zToFront } from "../lib/pieceStack";
import { boardScale, layoutPieceBatch, sameWidthSizes } from "../lib/pieceLayout";
import type { MarkPayload } from "../lib/markupCache";
import type { PickerImage } from "../lib/overlay/pickerImages";
import type { useDeleteMark, useUpdateMark } from "../api";
import type { UploadedPiece } from "./usePieceUploads";
import { boxBetween, groupLock, groupMove, marksInBox, toggleSelected, type Box, type Moved } from "../lib/pieceSelect";
import type { Limits } from "../lib/boardExtent";
import type { MarkStyle, MediaMark } from "../types";
import { notifyError } from "../util";

type Point = { x: number; y: number };

type Args = {
  marks: MediaMark[];
  /** The board <img>: its client rect maps screen px to board px at any zoom. */
  imgRef: RefObject<HTMLImageElement | null>;
  frameRef: RefObject<HTMLDivElement | null>;
  /** The board's size in the editor's own (unzoomed) px. */
  boardW: number;
  boardH: number;
  /** The editor's create: on screen at once, saved behind, on the undo stack. */
  create: (mark: MarkPayload, style: Partial<MarkStyle>) => unknown;
  updateMark: ReturnType<typeof useUpdateMark>;
  deleteMark: ReturnType<typeof useDeleteMark>;
  /** Drop a mark from the undo stack (it is being removed another way). */
  forget: (id: number) => void;
  /** Whether something else (the piece picker) owns Escape just now. */
  escapeTaken: boolean;
  /** Where a piece's centre may go: the board as it is now (grown or not) plus its margin. */
  limits: Limits;
};

/** `others` are the rest of a group being moved (unlocked, as they were at the press); `g` holds
 *  every moving mark's previewed geometry. `start` is a piece unless the group was picked up by
 *  one of its other marks. */
type Drag = {
  id: number; handle: PieceHandle; start: MediaMark; from: Point; others: MediaMark[];
  g: Map<number, Moved> | null;
};
const round4 = (n: number) => Math.round(n * 1e4) / 1e4;
/** The PATCH that moves an ink, text or stamp mark to `to`, rounded as stored; null if it has not moved. */
function inkPatch(m: MediaMark, to: Moved) {
  const points = to.points.map(([x, y]) => [round4(x), round4(y)] as [number, number]);
  return points.every(([x, y], i) => x === m.shape.points[i][0] && y === m.shape.points[i][1]) ? null : { points };
}
/** A box being dragged on empty board: `base` is the selection it adds to (Shift), `moved`
 *  whether it has left the click slop. */
type Marquee = { from: Point; to: Point; base: number[]; moved: boolean };
const MARQUEE_SLOP_PX = 4;
const plural = (n: number, one = "piece") => `${n} ${one}${n === 1 ? "" : "s"}`;

export function usePieceEditor({
  marks, imgRef, frameRef, boardW, boardH, create, updateMark, deleteMark, forget, escapeTaken, limits,
}: Args) {
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  /** The pieces mid-drag, as previewed. Cleared when their saves settle, not on release:
   *  the cache takes the new geometry a few microtasks later (see `moving` in MarkupCanvas). */
  const [live, setLive] = useState<null | Map<number, Moved>>(null);
  /** Whether the pointer is down on a moving drag: the cursor's "grabbing". Ends on release,
   *  ahead of `live`, which stays until the save settles so the piece does not jump back. */
  const [held, setHeld] = useState(false);
  const drag = useRef<Drag | null>(null);
  const marquee = useRef<Marquee | null>(null);
  /** The box being dragged, in board px, once it has left the click slop. */
  const [marqueeBox, setMarqueeBox] = useState<Box | null>(null);

  /** The marks as drawn: the pieces being dragged at their previewed geometry. */
  const shown = useMemo(() => (live == null ? marks : marks.map((m) => {
    const g = live.get(m.id);
    if (!g) return m;
    return { ...m, shape: { ...m.shape, points: g.points, ...(g.w != null ? { w: g.w, rot: g.rot } : {}) } } as MediaMark;
  })), [marks, live]);
  /** The selected marks, as drawn: pieces, and ink, text and stamps. One removed meanwhile
   *  drops out of it. */
  const selection = useMemo(() => shown.filter((m) => selectedIds.includes(m.id)), [shown, selectedIds]);
  /** The one selected piece: its handles and stacking show only when it is alone. */
  const selected = selection.length === 1 && selection[0].kind === "piece" ? selection[0] : null;
  const hasSelection = selection.length > 0;

  const deselect = useCallback(() => setSelectedIds([]), []);

  // Escape lets go of the selection (the editor's modal stays open: see holdsEscape).
  useEffect(() => {
    if (!hasSelection || escapeTaken) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isTypingTarget(e.target)) setSelectedIds([]);
    };
    // Capture, as Mantine's own Escape listener is.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [hasSelection, escapeTaken]);

  /** Board px per screen px, and where the board's (0,0) is on screen. */
  const view = (): ViewTransform | null => {
    const r = imgRef.current?.getBoundingClientRect();
    if (!r || !boardW || !boardH || !r.width) return null;
    return { scale: r.width / boardW, offset: { x: r.left, y: r.top } };
  };
  const toBoard = (v: ViewTransform, e: { clientX: number; clientY: number }): Point =>
    ({ x: (e.clientX - v.offset.x) / v.scale, y: (e.clientY - v.offset.y) / v.scale });

  const begin = (e: React.PointerEvent, m: MediaMark, handle: PieceHandle, v: ViewTransform, others: MediaMark[] = []) => {
    drag.current = { id: m.id, handle, start: m, from: toBoard(v, e), others, g: null };
    (e.target as Element).setPointerCapture?.(e.pointerId);
  };

  /** A press on one of the selected piece's handles (corners, rotate) starts that drag.
   *  Tried before anything else, as the rotate handle sits outside the piece. */
  const pressHandle = (e: React.PointerEvent): boolean => {
    const v = view();
    if (!selected || selected.shape.locked || !v) return false;
    const h = pieceHandleAt(selected, boardW, boardH, v, { x: e.clientX, y: e.clientY });
    if (h == null || h === "body") return false;
    begin(e, selected, h, v);
    return true;
  };

  /** A press on a mark with the Move tool. True when it was dealt with here; false for a plain
   *  press on ink, text or a stamp that is not part of a group, which the editor moves itself.
   *
   *  A press on a piece selects it; an unlocked one starts moving. With Shift any mark is added
   *  to the selection, or taken out, and nothing moves. A press on one of several selected
   *  marks keeps them all and moves the unlocked ones together; a locked piece has nothing to
   *  move, so it becomes the only one selected. */
  const pressMark = (e: React.PointerEvent, m: MediaMark): boolean => {
    if (e.shiftKey) { setSelectedIds((ids) => toggleSelected(ids, m.id)); return true; }
    const grouped = selection.length > 1 && selection.some((o) => o.id === m.id);
    if (m.kind !== "piece" && !grouped) return false;
    const v = view();
    if (!grouped || m.shape.locked) setSelectedIds([m.id]);
    if (m.shape.locked || !v) return true;
    begin(e, m, "body", v, grouped ? selection.filter((o) => o.id !== m.id && !o.shape.locked) : []);
    return true;
  };

  /** A press on empty board starts a box: on release, the pieces it touches are selected
   *  (added to the selection with Shift). A press that never moves deselects, as before. */
  const pressBoard = (e: React.PointerEvent) => {
    const v = view();
    if (!v) { if (!e.shiftKey) setSelectedIds([]); return; }
    const at = toBoard(v, e);
    marquee.current = { from: at, to: at, base: e.shiftKey ? selectedIds : [], moved: false };
    (e.target as Element).setPointerCapture?.(e.pointerId);
  };

  /** Drop a drag whose piece a teammate has locked or removed meanwhile (their change
   *  arrived live): it goes back to its saved place, quietly, with nothing sent.
   *  True when the drag was dropped. */
  const dropIfGone = (d: Drag): boolean => {
    const now = marks.find((m) => m.id === d.id);
    if (now && !now.shape.locked) return false;
    drag.current = null;
    setHeld(false);
    setLive(null);
    return true;
  };

  /** True when the move belonged to a piece drag or a box. */
  const move = (e: React.PointerEvent): boolean => {
    const q = marquee.current;
    if (q) {
      const v = view();
      if (!v) return true;
      q.to = toBoard(v, e);
      q.moved ||= Math.hypot(q.to.x - q.from.x, q.to.y - q.from.y) * v.scale > MARQUEE_SLOP_PX;
      if (q.moved) setMarqueeBox(boxBetween(q.from, q.to));
      return true;
    }
    const d = drag.current;
    if (!d) return false;
    if (dropIfGone(d)) return true;
    const v = view();
    if (!v) return true;
    const to = toBoard(v, e);
    d.g = d.others.length > 0
      ? groupMove([d.start, ...d.others], (to.x - d.from.x) / boardW, (to.y - d.from.y) / boardH, limits)
      : new Map([[d.id, dragPiece(d.start, boardW, boardH, d.handle, d.from, to, e.shiftKey, limits)]]);
    setLive(d.g);
    setHeld(true);
    return true;
  };

  /** Run several saves at once, with at most one error toast however many are refused.
   *  mutateAsync, not per-mutate callbacks: those run only for the last mutate call on the hook. */
  const saveAll = (saves: Promise<unknown>[], failed: (n: number) => string) =>
    Promise.allSettled(saves).then((results) => {
      const failures = results.flatMap((r) => (r.status === "rejected" ? [r.reason] : []));
      if (failures.length > 0) notifyError(saves.length === 1 ? failures[0] : failed(failures.length));
    });

  /** True when the release ended a piece drag or a box. */
  const release = (): boolean => {
    const q = marquee.current;
    if (q) {
      marquee.current = null;
      setMarqueeBox(null);
      if (!q.moved) { setSelectedIds(q.base); return true; }
      const inBox = marksInBox(marks, boardW, boardH, boxBetween(q.from, q.to));
      setSelectedIds([...q.base, ...inBox.filter((id) => !q.base.includes(id))]);
      return true;
    }
    const d = drag.current;
    if (!d) return false;
    if (dropIfGone(d)) return true;
    drag.current = null;
    setHeld(false);
    const g = d.g;
    // A piece of the group that a teammate locked or removed mid-drag is left where it was.
    const movable = [d.start, ...d.others].filter((s) => marks.some((m) => m.id === s.id && !m.shape.locked));
    const patches = movable.flatMap((s) => {
      const to = g?.get(s.id);
      const patch = !to ? null
        : s.kind === "piece" ? piecePatch(s, d.handle, to as PieceGeometry) : inkPatch(s, to);
      return patch ? [{ markId: s.id, ...patch }] : [];
    });
    if (patches.length === 0) {
      setLive(null);
      // A click on one of several selected pieces, with no move: that one alone is selected.
      if (d.others.length > 0) setSelectedIds([d.id]);
      return true;
    }
    void saveAll(patches.map((p) => updateMark.mutateAsync(p)),
      (n) => `Couldn't move ${n} of them — someone may have locked a piece; try again.`)
      .finally(() => setLive(null));
    return true;
  };

  const cancel = () => {
    if (marquee.current) { marquee.current = null; setMarqueeBox(null); }
    if (!drag.current) return;
    drag.current = null;
    setHeld(false);
    setLive(null);
  };

  /** One piece: lock or unlock it. Several: lock the ones still unlocked, or, when all are
   *  locked, unlock them all (see groupLock). */
  const toggleLock = () => {
    const plan = groupLock(selection);
    if (!plan) return;
    void saveAll(plan.ids.map((id) => updateMark.mutateAsync({ markId: id, piece: { locked: plan.locked } })),
      (n) => `Couldn't ${plan.locked ? "lock" : "unlock"} ${plural(n)} — try again.`);
  };

  /** Save a stacking action's z changes (usually one), optimistically (as Lock). A plan of several
   *  saves shows at most one error toast, however many are refused. */
  const setZ = (plan: StackPlan | null) => {
    if (!selected || selected.shape.locked || plan == null) return;
    void saveAll(plan.map(({ id, z }) => updateMark.mutateAsync({ markId: id, piece: { z } })),
      (n) => `Couldn't restack ${plural(n)} — the order may have changed; try again.`);
  };
  /** The z each stacking button would save, or null where it is not available. */
  const stack = useMemo(() => (selected && !selected.shape.locked ? {
    forward: zForward(shown, selected.id, boardW, boardH),
    backward: zBackward(shown, selected.id, boardW, boardH),
    front: zToFront(shown, selected.id),
    back: zToBack(shown, selected.id),
  } : { forward: null, backward: null, front: null, back: null }), [shown, selected, boardW, boardH]);

  /** Remove what is selected, ink included, except locked pieces: those stay, and stay selected. */
  const remove = () => {
    const open = selection.filter((m) => !m.shape.locked);
    if (open.length === 0) return;
    open.forEach((m) => forget(m.id));
    void saveAll(open.map((m) => deleteMark.mutateAsync(m.id)), (n) => `Couldn't remove ${n} of them — try again.`);
    setSelectedIds((ids) => ids.filter((id) => !open.some((m) => m.id === id)));
  };

  /** One new piece per chosen picture of the puzzle and per picture already uploaded from the
   *  computer, in the middle of what is on screen. Each puzzle picture is loaded first for its
   *  shape; one that will not load is left out, with one toast. */
  const addPieces = async (chosen: PickerImage[], uploaded: UploadedPiece[] = [], sameWidth = false) => {
    const img = imgRef.current?.getBoundingClientRect();
    const frame = frameRef.current?.getBoundingClientRect();
    if (!img || !frame || chosen.length + uploaded.length === 0) return;
    if (!(img.width > 0 && img.height > 0 && boardW > 0 && boardH > 0)) {
      notifyError("The picture is still loading — try again in a moment.");
      return;
    }
    // Read now: the view may move while the sources load. As normalised board coordinates.
    const view = {
      left: (frame.left - img.left) / img.width, right: (frame.right - img.left) / img.width,
      top: (frame.top - img.top) / img.height, bottom: (frame.bottom - img.top) / img.height,
    };
    const sizes = await Promise.all(chosen.map((c) => naturalSize(c.url)));
    const fromPuzzle = chosen.flatMap((c, i) => (sizes[i] ? [{ mediaId: c.mediaId, s: sizes[i] as { w: number; h: number } }] : []));
    const ok = [...fromPuzzle, ...uploaded.map((u) => ({ mediaId: u.mediaId, s: u.size }))].map((o) => (
      { ...o, ar: Math.min(100, Math.max(0.01, Math.round((o.s.h / o.s.w) * 10000) / 10000)) }));
    // The board's scale so far, from the pieces already on it (their sources' natural widths).
    const existing = marks.filter((m) => m.kind === "piece" && m.shape.media != null && m.shape.w != null);
    const mediaIds = [...new Set(existing.map((m) => m.shape.media as number))];
    const natural = new Map(await Promise.all(mediaIds.map(async (id) => [id, (await naturalSize(`/api/media/${id}`))?.w] as const)));
    const scale = boardScale(existing.map((m) => ({ w: m.shape.w as number, naturalW: natural.get(m.shape.media as number) })), boardW);
    // Relative scale kept: one scale (the board's if it has one, else fitted to the view), inside the server's margin.
    const batch = ok.map((o) => o.s);
    const { widths, points } = layoutPieceBatch(sameWidth ? sameWidthSizes(batch) : batch, view, boardW, boardH, scale, limits);
    const zs = newPieceZs(marks, ok.length);
    ok.forEach(({ mediaId, ar }, i) => {
      create({ kind: "piece", points: [points[i]], media: mediaId, w: widths[i], ar, rot: 0, locked: false,
               ...(zs[i] != null ? { z: zs[i] } : {}) }, {});
    });
    const skipped = chosen.length - fromPuzzle.length;
    if (skipped > 0) {
      notifyError(skipped === 1
        ? "One picture couldn't be loaded, so it wasn't added."
        : `${skipped} pictures couldn't be loaded, so they weren't added.`);
    }
  };

  return {
    shown, selected, selection, hasSelection, marqueeBox, deselect, pressHandle, pressMark, pressBoard, move, release,
    /** The previewed points of the marks being moved as a group, by id (null when none are). */
    live,
    cancel, toggleLock, remove, addPieces, stack, setZ,
    dragging: held,
  };
}
