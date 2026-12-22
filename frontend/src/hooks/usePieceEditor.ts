/** The mark-up editor's jigsaw pieces: adding them, selecting one with the Move
 *  tool, dragging its body, corners or rotate handle, locking and removing.
 *  Kept out of MarkupCanvas, which calls in from its pointer handlers.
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
};

type Drag = { id: number; handle: PieceHandle; start: MediaMark; from: Point; g: PieceGeometry | null };

export function usePieceEditor({
  marks, imgRef, frameRef, boardW, boardH, create, updateMark, deleteMark, forget, escapeTaken,
}: Args) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  /** The piece mid-drag, as previewed. Cleared when its save settles, not on release:
   *  the cache takes the new geometry a few microtasks later (see `moving` in MarkupCanvas). */
  const [live, setLive] = useState<null | { id: number; g: PieceGeometry }>(null);
  /** Whether the pointer is down on a moving drag: the cursor's "grabbing". Ends on release,
   *  ahead of `live`, which stays until the save settles so the piece does not jump back. */
  const [held, setHeld] = useState(false);
  const drag = useRef<Drag | null>(null);

  /** The marks as drawn: the piece being dragged at its previewed geometry. */
  const shown = useMemo(() => (live == null ? marks : marks.map((m) => (
    m.id === live.id ? { ...m, shape: { ...m.shape, points: live.g.points, w: live.g.w, rot: live.g.rot } } : m
  ))), [marks, live]);
  const selected = shown.find((m) => m.id === selectedId && m.kind === "piece") ?? null;

  const deselect = useCallback(() => setSelectedId(null), []);

  // Escape lets go of the selection (the editor's modal stays open: see holdsEscape).
  useEffect(() => {
    if (selected == null || escapeTaken) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isTypingTarget(e.target)) setSelectedId(null);
    };
    // Capture, as Mantine's own Escape listener is.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [selected, escapeTaken]);

  /** Board px per screen px, and where the board's (0,0) is on screen. */
  const view = (): ViewTransform | null => {
    const r = imgRef.current?.getBoundingClientRect();
    if (!r || !boardW || !boardH || !r.width) return null;
    return { scale: r.width / boardW, offset: { x: r.left, y: r.top } };
  };
  const toBoard = (v: ViewTransform, e: { clientX: number; clientY: number }): Point =>
    ({ x: (e.clientX - v.offset.x) / v.scale, y: (e.clientY - v.offset.y) / v.scale });

  const begin = (e: React.PointerEvent, m: MediaMark, handle: PieceHandle, v: ViewTransform) => {
    drag.current = { id: m.id, handle, start: m, from: toBoard(v, e), g: null };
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

  /** A press on a piece selects it; an unlocked one starts moving. */
  const pressPiece = (e: React.PointerEvent, m: MediaMark) => {
    setSelectedId(m.id);
    const v = view();
    if (m.shape.locked || !v) return;
    begin(e, m, "body", v);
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
    if (!now) setSelectedId(null);
    return true;
  };

  /** True when the move belonged to a piece drag. */
  const move = (e: React.PointerEvent): boolean => {
    const d = drag.current;
    if (!d) return false;
    if (dropIfGone(d)) return true;
    const v = view();
    if (!v) return true;
    d.g = dragPiece(d.start, boardW, boardH, d.handle, d.from, toBoard(v, e), e.shiftKey);
    setLive({ id: d.id, g: d.g });
    setHeld(true);
    return true;
  };

  /** True when the release ended a piece drag. */
  const release = (): boolean => {
    const d = drag.current;
    if (!d) return false;
    if (dropIfGone(d)) return true;
    drag.current = null;
    setHeld(false);
    const patch = d.g ? piecePatch(d.start, d.handle, d.g) : null;
    if (!patch) { setLive(null); return true; }
    updateMark.mutate({ markId: d.id, ...patch }, {
      onError: (err) => notifyError(err),
      onSettled: () => setLive(null),
    });
    return true;
  };

  const cancel = () => {
    if (!drag.current) return;
    drag.current = null;
    setHeld(false);
    setLive(null);
  };

  const toggleLock = () => {
    if (!selected) return;
    updateMark.mutate({ markId: selected.id, piece: { locked: !selected.shape.locked } },
      { onError: (err) => notifyError(err) });
  };

  /** Save a stacking action's z changes (usually one), optimistically (as Lock). A plan of several
   *  saves shows at most one error toast, however many are refused. */
  const setZ = (plan: StackPlan | null) => {
    if (!selected || selected.shape.locked || plan == null) return;
    // mutateAsync, not per-mutate callbacks: those run only for the last mutate call on the hook.
    void Promise.allSettled(plan.map(({ id, z }) => updateMark.mutateAsync({ markId: id, piece: { z } })))
      .then((results) => {
        const failures = results.flatMap((r) => (r.status === "rejected" ? [r.reason] : []));
        if (failures.length === 0) return;
        notifyError(plan.length === 1 ? failures[0]
          : `Couldn't restack ${failures.length} ${failures.length === 1 ? "piece" : "pieces"} — the order may have changed; try again.`);
      });
  };
  /** The z each stacking button would save, or null where it is not available. */
  const stack = useMemo(() => (selected && !selected.shape.locked ? {
    forward: zForward(shown, selected.id, boardW, boardH),
    backward: zBackward(shown, selected.id, boardW, boardH),
    front: zToFront(shown, selected.id),
    back: zToBack(shown, selected.id),
  } : { forward: null, backward: null, front: null, back: null }), [shown, selected, boardW, boardH]);

  const remove = () => {
    if (!selected || selected.shape.locked) return;
    forget(selected.id);
    deleteMark.mutate(selected.id, { onError: (err) => notifyError(err) });
    setSelectedId(null);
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
    const { widths, points } = layoutPieceBatch(sameWidth ? sameWidthSizes(batch) : batch, view, boardW, boardH, scale);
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
    shown, selected, deselect, pressHandle, pressPiece, move, release, cancel, toggleLock, remove, addPieces, stack, setZ,
    dragging: held,
  };
}
