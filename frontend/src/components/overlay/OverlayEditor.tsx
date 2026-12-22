/** The overlay tool's editing surface: three stacked canvases (underlay,
 *  scene, chrome), the view (fit, zoom, pan), pointer and keyboard input,
 *  and adding images by paste, drop or the Add images picker. State lives in
 *  overlayReducer; the layer list / panel render through `renderSidebar`,
 *  the modal's buttons through `renderToolbar`. Nothing here uploads. */
import { Button, Center, Group, Loader, Modal, Stack, Text } from "@mantine/core";
import { useElementSize, useMergedRef } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { IconFocusCentered, IconPhotoPlus } from "@tabler/icons-react";
import { useCallback, useEffect, useReducer, useRef, useState, type ReactNode } from "react";
import { useSpaceHeld, useWheelPan, useWheelZoom } from "../../hooks/useZoomPan";
import { clampFitZoom, isPanPress, zoomAt, type ViewTransform } from "../../lib/canvasMath";
import {
  bgToCropSource, cropHandleAt, cropHandlePoints, dragCrop, sceneForCanvas, type CropHandle,
} from "../../lib/overlay/crop";
import { drawChrome, drawScene, drawUnderlay } from "../../lib/overlay/draw";
import { dragLayer, fitView, handleAt, handlePoints, nudge } from "../../lib/overlay/geometry";
import { pickLayer } from "../../lib/overlay/hitTest";
import {
  CANVAS_ATTR, checkerPattern, controlKeyAction, CONTROLS_ATTR, cursorFor, fetchBlob, keyScope,
  loadSource, modifierAction, movedPastSlop, releaseClick, releaseSource, scaledCtx, strayControlsFocus, type KeyScope,
  type KeyTargetLike,
  type LoadedSource,
} from "../../lib/overlay/load";
import {
  applyCropActions, initialOverlayState, overlayReducer, type OverlayAction, type OverlayState,
} from "../../lib/overlay/state";
import type { Crop, Handle, Layer, Point } from "../../lib/overlay/types";
import type { MediaMark } from "../../types";
import { imageFromClipboard, notifyError } from "../../util";
import { copyOverlay } from "./overlayExport";
import type { PickerImage } from "../../lib/overlay/pickerImages";
import { OverlayAddPicker, type OverlayAdd } from "./OverlayPicker";

export type OverlayImages = Map<string, CanvasImageSource>;

type Props = {
  /** `initial[0]` (if any) is the background. */
  initial: { id: string; label: string; url: string; marks?: MediaMark[] }[];
  /** The puzzle's pictures, offered again by Add images. */
  pictures: PickerImage[];
  onDirtyChange: (dirty: boolean) => void;
  renderSidebar: (s: OverlayState, dispatch: React.Dispatch<OverlayAction>, images: OverlayImages) => ReactNode;
  renderToolbar?: (
    s: OverlayState, dispatch: React.Dispatch<OverlayAction>, images: OverlayImages, fit: () => void,
  ) => ReactNode;
};

/** A press that may still turn out to be a click: where it went down (screen
 *  px) and whether it has since moved past the click slop. */
type Click = { down: Point; moved: boolean };

type Drag =
  | { kind: "pan"; pointerId: number; from: Point; start: ViewTransform }
  /** `click` is set for a body drag, which only starts (selecting `id` and
   *  moving it) once the press leaves the click slop; a release before that
   *  is a click. */
  | { kind: "layer"; pointerId: number; id: string; handle: Handle; start: Layer; from: Point; click: Click | null }
  /** A press on no box: a click there deselects; a drag does nothing. */
  | { kind: "press"; pointerId: number; click: Click }
  /** `from` is in the layer's source px (crop-mode frame). */
  | { kind: "crop"; pointerId: number; layer: Layer; handle: CropHandle; start: Crop; from: Point };

const SCALE_STEP = 1.02;

const CANVAS_STYLE: React.CSSProperties = {
  position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none",
};

const toBg = (p: Point, v: ViewTransform): Point => ({
  x: (p.x - v.offset.x) / v.scale,
  y: (p.y - v.offset.y) / v.scale,
});

export function OverlayEditor({ initial, pictures, onDirtyChange, renderSidebar, renderToolbar }: Props) {
  const [adding, setAdding] = useState(false);
  const [state, dispatch] = useReducer(overlayReducer, initialOverlayState);
  const [images, setImages] = useState<OverlayImages>(() => new Map());
  const [view, setView] = useState<ViewTransform>({ scale: 1, offset: { x: 0, y: 0 } });
  const [cursor, setCursor] = useState("default");
  /** The initial pictures are still being fetched and decoded. */
  const [loadingInitial, setLoadingInitial] = useState(initial.length > 0);
  const { spaceHeld, spaceRef } = useSpaceHeld();
  const [panning, setPanning] = useState(false);

  // Window/document listeners read these rather than re-subscribing per render.
  const stateRef = useRef(state);
  stateRef.current = state;
  const viewRef = useRef(view);
  viewRef.current = view;
  const imagesRef = useRef(images);
  imagesRef.current = images;
  // The session's images are kept while it lasts (undo can bring a removed
  // layer back) and freed when the editor goes away. An image that finishes
  // loading after that is freed on arrival; see addLoaded.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      for (const source of imagesRef.current.values()) releaseSource(source);
    };
  }, []);
  /** The scale the last fit() produced; zoom is limited relative to it. */
  const fitScaleRef = useRef(1);
  /** Codes of held keys whose repeats make one undo step (arrows, + − [ ]). */
  const heldKeys = useRef(new Set<string>());

  const { ref: sizeRef, width, height } = useElementSize();
  const sizeNow = useRef({ w: 0, h: 0 });
  sizeNow.current = { w: width, h: height };
  const containerRef = useRef<HTMLDivElement | null>(null);
  const underRef = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef<HTMLCanvasElement>(null);
  const chromeRef = useRef<HTMLCanvasElement>(null);
  const checker = useRef<CanvasPattern | string | null>(null);

  const drag = useRef<Drag | null>(null);
  /** Where the last click ended (screen px); null after a drag. */
  const lastClick = useRef<Point | null>(null);
  const hasBackground = useRef(false);
  const bgCentre = useRef<Point>({ x: 0, y: 0 });
  const fittedFor = useRef<string | null>(null);
  const counters = useRef({ added: 0, pasted: 0 });

  const onDirtyRef = useRef(onDirtyChange);
  onDirtyRef.current = onDirtyChange;
  useEffect(() => {
    onDirtyRef.current(state.dirty);
  }, [state.dirty]);

  const fit = useCallback(() => {
    lastClick.current = null; // the click chain is in screen px
    const bg = stateRef.current.scene.background;
    const { w, h } = sizeNow.current;
    if (bg && w > 0 && h > 0) {
      const v = fitView(bg, w, h, stateRef.current.scene.layers);
      fitScaleRef.current = v.scale;
      setView(v);
    }
  }, []);

  // Fit once per background (first load, and after "Use as background").
  const bg = state.scene.background;
  // hasBackground runs ahead of state within a batch of adds; it follows
  // state back when undo takes the background away, so the next image
  // becomes the background (and its reduction notice is shown), and forward
  // again when redo brings it back, so the next image is a layer.
  useEffect(() => {
    hasBackground.current = bg != null;
  }, [bg]);
  useEffect(() => {
    if (!bg || width <= 0 || height <= 0 || fittedFor.current === bg.id) return;
    fittedFor.current = bg.id;
    const fitted = fitView(bg, width, height, state.scene.layers);
    fitScaleRef.current = fitted.scale;
    setView(fitted);
  }, [bg, width, height]);

  /** Store a prepared source and add it to the scene (background if none yet). */
  const addLoaded = useCallback((id: string, label: string, src: LoadedSource) => {
    if (!alive.current) {
      releaseSource(src.source);
      return;
    }
    const becomesBackground = !hasBackground.current;
    hasBackground.current = true;
    setImages((m) => new Map(m).set(id, src.source));
    let at: Point;
    if (becomesBackground) {
      bgCentre.current = { x: src.w / 2, y: src.h / 2 };
      at = bgCentre.current;
    } else if (fittedFor.current === null) {
      // Added in the same batch as the background, before the first fit.
      at = bgCentre.current;
    } else {
      const { w, h } = sizeNow.current;
      at = toBg({ x: w / 2, y: h / 2 }, viewRef.current);
    }
    dispatch({ type: "addImage", id, label, srcW: src.w, srcH: src.h, w: src.w, h: src.h, at });
    if (becomesBackground && src.reduced) {
      notifications.show({ message: `Background reduced to ${src.w}×${src.h} for editing` });
    }
  }, []);

  /** Add files in order, so the first becomes the background if there is none. */
  const addFiles = useCallback(async (files: File[], pasted: boolean) => {
    for (const f of files) {
      try {
        const src = await loadSource(f, undefined);
        const c = counters.current;
        const label = pasted ? `Pasted ${++c.pasted}` : f.name || `Image ${c.added + 1}`;
        addLoaded(`added-${++c.added}`, label, src);
      } catch (e) {
        notifyError(e);
      }
    }
  }, [addLoaded]);

  /** From Add images: the puzzle's pictures first (fetched together, added in order), then
   *  the files. Each is a new layer, so a picture already in the overlay can be added again. */
  const addChosen = useCallback(async (chosen: OverlayAdd[], files: File[]) => {
    const results = await Promise.allSettled(
      chosen.map(async (im) => loadSource(await fetchBlob(im.url), im.marks)),
    );
    results.forEach((r, i) => {
      if (r.status === "fulfilled") addLoaded(`added-${++counters.current.added}`, chosen[i].label, r.value);
      else notifyError(r.reason);
    });
    await addFiles(files, false);
  }, [addLoaded, addFiles]);

  // Initial images: load in parallel, add in the given order. Read once, on mount.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const results = await Promise.allSettled(
        initial.map(async (im) => loadSource(await fetchBlob(im.url), im.marks)),
      );
      if (cancelled) {
        for (const r of results) if (r.status === "fulfilled") releaseSource(r.value.source);
        return;
      }
      // Only the initial batch so far: nothing to discard, so the session
      // starts clean (an image pasted or dropped meanwhile keeps it dirty).
      const untouched = counters.current.added === 0;
      results.forEach((r, i) => {
        if (r.status === "fulfilled") addLoaded(initial[i].id, initial[i].label, r.value);
        else notifyError(r.reason);
      });
      if (untouched) dispatch({ type: "markSaved" });
      setLoadingInitial(false);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // ---- drawing ----
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      const dpr = window.devicePixelRatio || 1;
      const size = { w: width, h: height };
      const ctxs = [underRef, sceneRef, chromeRef].map((r) => {
        const c = r.current;
        if (!c) return null;
        const W = Math.max(1, Math.round(width * dpr));
        const H = Math.max(1, Math.round(height * dpr));
        if (c.width !== W) c.width = W;
        if (c.height !== H) c.height = H;
        const ctx = c.getContext("2d");
        return ctx ? scaledCtx(ctx, dpr) : null;
      });
      const [under, scene, chrome] = ctxs;
      const background = state.scene.background;
      if (!background) {
        for (const c of ctxs) {
          c?.setTransform(1, 0, 0, 1, 0, 0);
          c?.clearRect(0, 0, width, height);
        }
        return;
      }
      if (under) {
        checker.current ??= checkerPattern(under);
        drawUnderlay(under, background, view, size, checker.current);
      }
      if (scene) drawScene(scene, sceneForCanvas(state.scene, state.selectedId, state.cropMode), images, view, size);
      if (chrome) {
        drawChrome(chrome, state.scene, state.selectedId, view, size, {
          cropMode: state.cropMode,
          cropDraft: state.cropDraft,
          cropImage: state.selectedId ? images.get(state.selectedId) : undefined,
        });
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [state.scene, state.selectedId, state.cropMode, state.cropDraft, view, width, height, images]);

  // ---- view: wheel zoom and scroll ----
  const zoom = useCallback((factor: number, ax: number, ay: number) => {
    lastClick.current = null; // the click chain is in screen px
    setView((v) => {
      const z = zoomAt(v, factor, ax, ay);
      // Clamp relative to Fit, then re-anchor on the clamped scale.
      const scale = clampFitZoom(z.scale, fitScaleRef.current);
      return scale === z.scale ? z : zoomAt(v, scale / v.scale, ax, ay);
    });
  }, []);
  const zoomAboutCentre = (factor: number) => zoom(factor, width / 2, height / 2);
  const wheelZoomRef = useWheelZoom(zoom);

  const pan = useCallback((dx: number, dy: number) => {
    lastClick.current = null; // the click chain is in screen px
    setView((v) => ({ scale: v.scale, offset: { x: v.offset.x - dx, y: v.offset.y - dy } }));
  }, []);
  const wheelPanRef = useWheelPan(pan);
  const containerRefs = useMergedRef(containerRef, sizeRef, wheelZoomRef, wheelPanRef);

  // ---- pointer ----
  const localPoint = (e: React.PointerEvent): Point => {
    const r = containerRef.current?.getBoundingClientRect();
    return { x: e.clientX - (r?.left ?? 0), y: e.clientY - (r?.top ?? 0) };
  };

  /** In crop mode: the layer being cropped and its draft, if any. */
  const cropTarget = (s: OverlayState) => {
    const layer = s.cropMode ? s.scene.layers.find((l) => l.id === s.selectedId) : undefined;
    return layer && s.cropDraft ? { layer, draft: s.cropDraft } : null;
  };

  const hoverCursor = (p: Point) => {
    const s = stateRef.current;
    const v = viewRef.current;
    const ct = cropTarget(s);
    if (ct) {
      const h = cropHandleAt(ct.layer, ct.draft, v, p);
      let angle = 0;
      if (h && h !== "body") {
        const hp = cropHandlePoints(ct.layer, ct.draft, v);
        const mid = { x: (hp.nw.x + hp.se.x) / 2, y: (hp.nw.y + hp.se.y) / 2 };
        angle = (Math.atan2(hp[h].y - mid.y, hp[h].x - mid.x) * 180) / Math.PI;
      }
      return setCursor(cursorFor(h, angle));
    }
    const sel = s.scene.layers.find((l) => l.id === s.selectedId && l.visible);
    if (!sel || s.cropMode) return setCursor("default");
    const h = handleAt(sel, v, p);
    let angle = 0;
    if (h && h !== "body" && h !== "rotate") {
      const hp = handlePoints(sel, v)[h];
      const c = { x: sel.cx * v.scale + v.offset.x, y: sel.cy * v.scale + v.offset.y };
      angle = (Math.atan2(hp.y - c.y, hp.x - c.x) * 180) / Math.PI;
    }
    setCursor(cursorFor(h, angle));
  };

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    // Blur a focused panel field first, so its onBlur endGesture is
    // dispatched before any gesture this press opens: otherwise the field's
    // gesture would absorb the drag's beginGesture and close under it,
    // leaving every pointer move its own undo step.
    const active = document.activeElement;
    if (active instanceof HTMLElement && active !== e.currentTarget) active.blur();
    // Explicit: the middle-button mousedown preventDefault also stops focusing.
    e.currentTarget.focus({ preventScroll: true });
    if (drag.current) return;
    const p = localPoint(e);
    if (isPanPress(e, spaceRef.current)) {
      e.preventDefault();
      lastClick.current = null;
      drag.current = { kind: "pan", pointerId: e.pointerId, from: p, start: viewRef.current };
      e.currentTarget.setPointerCapture?.(e.pointerId);
      setPanning(true);
      return;
    }
    if (e.button !== 0) return;
    const s = stateRef.current;
    const v = viewRef.current;
    if (s.cropMode) {
      lastClick.current = null;
      // Only the crop rect takes input; clicks elsewhere do nothing.
      const ct = cropTarget(s);
      const handle = ct ? cropHandleAt(ct.layer, ct.draft, v, p) : null;
      if (!ct || !handle) return;
      drag.current = {
        kind: "crop", pointerId: e.pointerId, layer: ct.layer, handle, start: ct.draft,
        from: bgToCropSource(ct.layer, toBg(p, v)),
      };
      e.currentTarget.setPointerCapture?.(e.pointerId);
      return;
    }
    // A handle of the selected layer wins. Otherwise the press may become a
    // body drag of the selected layer (inside its box) or else of the topmost
    // box under it, once it moves past the slop (see onPointerMove); a click
    // selects on release instead (see onPointerUp).
    const sel = s.scene.layers.find((l) => l.id === s.selectedId && l.visible);
    const handle = sel ? handleAt(sel, v, p) : null;
    const from = toBg(p, v);
    if (sel && handle && handle !== "body") {
      lastClick.current = null;
      dispatch({ type: "beginGesture" });
      drag.current = { kind: "layer", pointerId: e.pointerId, id: sel.id, handle, start: sel, from, click: null };
    } else {
      const pickedId = sel && handle === "body" ? sel.id : pickLayer(s.scene.layers, from, {});
      const candidate = s.scene.layers.find((l) => l.id === pickedId);
      const click = { down: p, moved: false };
      if (candidate) {
        dispatch({ type: "beginGesture" });
        drag.current = { kind: "layer", pointerId: e.pointerId, id: candidate.id, handle: "body", start: candidate, from, click };
      } else {
        if (s.selectedId) dispatch({ type: "select", id: null });
        drag.current = { kind: "press", pointerId: e.pointerId, click };
      }
    }
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    const p = localPoint(e);
    if (!d) return hoverCursor(p);
    if (d.pointerId !== e.pointerId) return;
    const click = d.kind === "press" || d.kind === "layer" ? d.click : null;
    if (click) {
      if (!click.moved && movedPastSlop(click.down, p)) {
        click.moved = true;
        // The drag starts: its layer becomes the selection (not an undo step).
        if (d.kind === "layer" && d.id !== stateRef.current.selectedId) dispatch({ type: "select", id: d.id });
      }
      // A press on no box never drags; a body drag waits for the slop.
      if (d.kind === "press" || !click.moved) return;
    }
    if (d.kind === "pan") {
      setView({
        scale: d.start.scale,
        offset: { x: d.start.offset.x + p.x - d.from.x, y: d.start.offset.y + p.y - d.from.y },
      });
    } else if (d.kind === "crop") {
      const to = bgToCropSource(d.layer, toBg(p, viewRef.current));
      const crop = dragCrop(d.start, d.handle, d.from, to, d.layer.srcW, d.layer.srcH);
      dispatch({ type: "setCropDraft", crop });
    } else if (d.kind === "layer") {
      const next = dragLayer(d.start, d.handle, d.from, toBg(p, viewRef.current), { shift: e.shiftKey });
      dispatch({ type: "updateLayer", id: d.id, patch: next });
    }
  };

  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.pointerId !== e.pointerId) return;
    if (d.kind === "layer") dispatch({ type: "endGesture" });
    drag.current = null;
    setPanning(false);
    const p = localPoint(e);
    const click = d.kind === "press" || d.kind === "layer" ? d.click : null;
    if (click) {
      // A cancelled press counts as a drag: it breaks the chain and selects nothing.
      const moved = e.type === "pointercancel" || click.moved || movedPastSlop(click.down, p);
      const r = releaseClick(lastClick.current, p, moved);
      lastClick.current = r.last;
      if (r.kind !== "drag") {
        // Click: the topmost box under the pointer; click again on the same
        // spot: the next one down. Selection only — never an undo step.
        const s = stateRef.current;
        const id = pickLayer(s.scene.layers, toBg(p, viewRef.current), r.kind === "repeat" ? { after: s.selectedId } : {});
        if (id !== s.selectedId) dispatch({ type: "select", id });
      }
    }
    hoverCursor(p);
  };

  // ---- drop ----
  const onDragOver = (e: React.DragEvent) => {
    if (e.dataTransfer.types.includes("Files")) e.preventDefault();
  };
  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    const files = Array.from(e.dataTransfer.files).filter((f) => f.type.startsWith("image/"));
    if (files.length > 0) void addFiles(files, false);
  };

  // ---- paste: capture phase, so PuzzleImages' document listener never sees it ----
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const file = imageFromClipboard(e.clipboardData);
      if (!file) return;
      e.preventDefault();
      e.stopPropagation();
      void addFiles([file], true);
    };
    document.addEventListener("paste", onPaste, true);
    return () => document.removeEventListener("paste", onPaste, true);
  }, [addFiles]);

  // ---- keyboard ----
  const copyResult = useCallback(
    () => copyOverlay(stateRef.current.scene, imagesRef.current),
    [],
  );

  useEffect(() => {
    /** Returns whether the key was handled (then it goes no further).
     *  `scope` says where focus is; see keyScope. */
    const handle = (e: KeyboardEvent, scope: KeyScope): boolean => {
      const s = stateRef.current;
      if (scope === "text" || scope === "elsewhere") return false;
      /** Undo / redo / copy; false (copy only) when page text is selected. */
      const runModifier = (action: "undo" | "redo" | "copy"): boolean => {
        // Not mid-drag: travelling ends the drag's undo step, so every later
        // pointer move would become a step of its own.
        if (action !== "copy") {
          if (!drag.current) dispatch({ type: action });
        }
        else if (window.getSelection()?.toString()) return false;
        else void copyResult();
        return true;
      };
      if (scope === "control") {
        // A focused control keeps its own keys (slider arrows, Space on a
        // button, dnd-kit's keyboard sensor); see controlKeyAction for the
        // ones that stay the editor's. An Esc a Mantine dropdown claims is its own.
        const target = e.target as Element | null;
        if (e.key === "Escape" && target?.getAttribute?.("data-mantine-stop-propagation") === "true") return false;
        const action = controlKeyAction(e, s);
        if (action === "cancelCrop") dispatch({ type: "setCropMode", on: false });
        else if (action === "deselect") dispatch({ type: "select", id: null });
        else if (action) return runModifier(action);
        else return false;
        return true;
      }
      if (e.ctrlKey || e.metaKey) {
        const action = modifierAction(e);
        return action ? runModifier(action) : false;
      }
      if (e.altKey) return false;
      if (e.code === "Space") {
        // useSpaceHeld tracks it; swallowed here so it does not scroll the modal.
        return true;
      }
      if (e.key === "Escape") {
        if (s.cropMode) dispatch({ type: "setCropMode", on: false });
        else if (s.selectedId) dispatch({ type: "select", id: null });
        else return false; // let the modal have it
        return true;
      }
      if (e.key === "Tab") {
        // Only from the canvas area (or nothing focused): elsewhere Tab must
        // keep moving focus, or the sidebar could never be reached by keyboard.
        if (scope !== "canvas") return false;
        // List order is top of the stack first; Tab walks down it.
        const order = s.scene.layers.filter((l) => l.visible).reverse();
        if (order.length === 0) return false;
        const i = order.findIndex((l) => l.id === s.selectedId);
        const step = e.shiftKey ? -1 : 1;
        const next = i < 0 ? (e.shiftKey ? order.length - 1 : 0) : (i + step + order.length) % order.length;
        dispatch({ type: "select", id: order[next].id });
        return true;
      }
      if (e.key === "f" || e.key === "F") {
        fit();
        return true;
      }
      if (s.cropMode) {
        if (e.key !== "Enter") return false;
        applyCropActions(s).forEach(dispatch);
        return true;
      }
      const sel = s.scene.layers.find((l) => l.id === s.selectedId);
      if (!sel) return false;
      const update = (patch: Partial<Layer>) => dispatch({ type: "updateLayer", id: sel.id, patch });
      /** A change from a key that auto-repeats when held: the whole hold,
       *  from first press to release, is one gesture and so one undo step.
       *  beginGesture is idempotent, and reopens the gesture if something
       *  (a drag, an undo) closed it mid-hold. */
      const held = (patch: Partial<Layer>) => {
        dispatch({ type: "beginGesture" });
        heldKeys.current.add(e.code);
        update(patch);
      };
      const step = e.shiftKey ? 10 : 1;
      const v = viewRef.current;
      switch (e.key) {
        case "ArrowLeft": held(nudge(sel, -step, 0, v)); return true;
        case "ArrowRight": held(nudge(sel, step, 0, v)); return true;
        case "ArrowUp": held(nudge(sel, 0, -step, v)); return true;
        case "ArrowDown": held(nudge(sel, 0, step, v)); return true;
        case "+": case "=":
          held({ sx: sel.sx * SCALE_STEP, sy: sel.sy * SCALE_STEP }); return true;
        case "-": case "_":
          held({ sx: sel.sx / SCALE_STEP, sy: sel.sy / SCALE_STEP }); return true;
        case "Delete": case "Backspace":
          dispatch({ type: "remove", id: sel.id }); return true;
        case "h": case "H":
          dispatch({ type: "toggleVisible", id: sel.id }); return true;
      }
      if (e.code === "BracketLeft" || e.code === "BracketRight") {
        const deg = (e.shiftKey ? 15 : 1) * (e.code === "BracketLeft" ? -1 : 1);
        held({ rot: sel.rot + deg });
        return true;
      }
      if (/^[0-9]$/.test(e.key)) {
        const d = Number(e.key);
        update({ opacity: d === 0 ? 1 : d / 10 });
        return true;
      }
      return false;
    };
    // Capture phase: the modal's focus trap (Tab) and close (Esc) must not
    // also act on a key the editor has used. Keys aimed at a focused control
    // are left alone (handle returns false), so they reach it untouched.
    const onKeyDown = (e: KeyboardEvent) => {
      const scope = keyScope(e.target as KeyTargetLike | null, containerRef.current);
      if (handle(e, scope)) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    /** Close a held key's gesture once no such key is held any more. */
    const releaseHeld = (code: string | null) => {
      if (heldKeys.current.size === 0) return;
      if (code === null) heldKeys.current.clear();
      else heldKeys.current.delete(code);
      if (heldKeys.current.size === 0) dispatch({ type: "endGesture" });
    };
    const onKeyUp = (e: KeyboardEvent) => {
      releaseHeld(e.code);
    };
    const onBlur = () => {
      releaseHeld(null);
    };
    window.addEventListener("keydown", onKeyDown, true);
    window.addEventListener("keyup", onKeyUp, true);
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("keyup", onKeyUp, true);
      window.removeEventListener("blur", onBlur);
    };
  }, [fit, copyResult]);

  const shownCursor = panning ? "grabbing" : spaceHeld ? "grab" : cursor;

  return (
    <Group align="stretch" gap="sm" wrap="nowrap" style={{ flex: 1, minHeight: 0 }}>
      <Stack gap="xs" style={{ flex: 1, minWidth: 0, minHeight: 0 }}>
        <Group gap="xs" {...{ [CONTROLS_ATTR]: "" }}>
          <Button size="xs" variant="light" leftSection={<IconPhotoPlus size={16} />} onClick={() => setAdding(true)}>
            Add images
          </Button>
          <Button size="xs" variant="light" leftSection={<IconFocusCentered size={16} />}
                  onClick={fit} disabled={!bg}>
            Fit (F)
          </Button>
          <Button size="xs" variant="default" onClick={() => zoomAboutCentre(1.4)} disabled={!bg}>+</Button>
          <Button size="xs" variant="default" onClick={() => zoomAboutCentre(1 / 1.4)} disabled={!bg}>−</Button>
          {renderToolbar?.(state, dispatch, images, fit)}
        </Group>
        <div
          ref={containerRefs}
          // Focusable, so clicking the canvas takes keyboard control back from
          // a sidebar control; data-autofocus makes it the modal's first focus.
          tabIndex={0}
          data-autofocus
          {...{ [CANVAS_ATTR]: "" }}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          // Stops middle-button autoscroll, which pointerdown cannot.
          onMouseDown={(e) => { if (e.button === 1) e.preventDefault(); }}
          onDragOver={onDragOver}
          onDrop={onDrop}
          style={{
            position: "relative", flex: 1, minHeight: 0, overflow: "hidden",
            touchAction: "none", userSelect: "none", cursor: shownCursor, outline: "none",
          }}
        >
          <canvas ref={underRef} style={CANVAS_STYLE} />
          <canvas ref={sceneRef} style={CANVAS_STYLE} />
          <canvas ref={chromeRef} style={CANVAS_STYLE} />
          {!bg && (
            <Center style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
              {loadingInitial ? (
                <Group gap="xs">
                  <Loader size="sm" />
                  <Text c="dimmed">{initial.length === 1 ? "Loading the picture…" : `Loading ${initial.length} pictures…`}</Text>
                </Group>
              ) : (
                <Text c="dimmed">Paste, drop or choose an image for the background</Text>
              )}
            </Center>
          )}
        </div>
      </Stack>
      <div
        {...{ [CONTROLS_ATTR]: "" }}
        style={{ display: "contents" }}
        // A click on a layer row leaves focus on the sidebar's scroll box,
        // where the layer keys don't reach; give it back to the canvas. On
        // release, so a dnd-kit row drag is over. Real controls keep focus.
        onPointerUp={() => {
          if (strayControlsFocus(document.activeElement)) containerRef.current?.focus({ preventScroll: true });
        }}
      >
        {renderSidebar(state, dispatch, images)}
      </div>
      {/* Mounted per opening, so each starts with nothing ticked. */}
      <Modal opened={adding} onClose={() => setAdding(false)} title="Add images" size="xl">
        {adding && (
          <OverlayAddPicker images={pictures} onCancel={() => setAdding(false)}
                            onAdd={(chosen, files) => { setAdding(false); void addChosen(chosen, files); }} />
        )}
      </Modal>
    </Group>
  );
}
