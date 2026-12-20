import { useEffect, useRef, useState } from "react";
import { isTypingTarget, wheelPanDelta } from "../lib/canvasMath";

/** Wires up ctrl+wheel (trackpad pinch is reported by browsers as a wheel
 *  event with ctrlKey set) to zoom about the cursor. A raw DOM listener, NOT
 *  React's onWheel: the synthetic wheel listener is passive, so preventDefault
 *  silently no-ops there and the browser's own page zoom fires underneath.
 *
 *  Extracted from CanvasView and MarkupCanvas, which wired this part up
 *  identically — only the `zoomAt` closure they pass in differs.
 *
 *  Returns a **callback ref** to put on the element, rather than taking a
 *  RefObject. A RefObject is filled in during commit without re-running any
 *  effect, so if the element is not in the tree on the render that mounts this
 *  hook, `ref.current` is null when the effect runs and nothing ever runs it
 *  again — the listener is never attached, permanently. That is not
 *  hypothetical: CanvasView renders a spinner while a canvas is still tiling
 *  and swaps in the real container *in place* when it flips to ready, so
 *  ctrl+wheel zoom was dead for the whole life of any canvas watched through
 *  that transition. A callback ref fires whenever the node itself appears or
 *  goes away, so attachment tracks the element instead of the mount. */
export function useWheelZoom(
  zoomAt: (factor: number, anchorX: number, anchorY: number) => void,
): (el: HTMLElement | null) => void {
  // State, not a ref: the point is to re-run the effect when the node changes.
  // setEl is identity-stable, so it is safe to use directly as the callback ref
  // (a fresh closure each render would detach and reattach on every render).
  const [el, setEl] = useState<HTMLElement | null>(null);

  useEffect(() => {
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      // 0.0015, not 0.01: a mouse wheel reports deltaY of ~100 per detent, so
      // the old factor was e^1 — one click zoomed 2.7x and flew straight past
      // whatever you were aiming at. ~1.16x per detent, and trackpad deltas
      // (which are much smaller) stay smooth.
      const factor = Math.exp(-e.deltaY * 0.0015);
      zoomAt(factor, e.clientX - rect.left, e.clientY - rect.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [el, zoomAt]);

  return setEl;
}

/** Whether Space is held, for "Space+drag pans". Window-level, ignored while
 *  typing, and cleared on blur so an alt-tab cannot leave it stuck. `spaceRef`
 *  is for event handlers that must read it without waiting for a render. */
export function useSpaceHeld(): { spaceHeld: boolean; spaceRef: React.MutableRefObject<boolean> } {
  const [spaceHeld, setSpaceHeld] = useState(false);
  const spaceRef = useRef(false);
  useEffect(() => {
    const set = (on: boolean) => {
      spaceRef.current = on;
      setSpaceHeld(on);
    };
    const down = (e: KeyboardEvent) => {
      if (e.code === "Space" && !isTypingTarget(e.target)) set(true);
    };
    const up = (e: KeyboardEvent) => {
      if (e.code === "Space") set(false);
    };
    const clear = () => set(false);
    // Capture: the overlay editor stops propagation of keys it uses.
    window.addEventListener("keydown", down, true);
    window.addEventListener("keyup", up, true);
    window.addEventListener("blur", clear);
    return () => {
      window.removeEventListener("keydown", down, true);
      window.removeEventListener("keyup", up, true);
      window.removeEventListener("blur", clear);
    };
  }, []);
  return { spaceHeld, spaceRef };
}

/** Plain wheel (and Shift+wheel) pans by the wheel delta; ctrl+wheel is
 *  useWheelZoom's. A callback ref for the same reason as useWheelZoom. */
export function useWheelPan(
  onPan: (dx: number, dy: number) => void,
): (el: HTMLElement | null) => void {
  const [el, setEl] = useState<HTMLElement | null>(null);
  useEffect(() => {
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey) return;
      e.preventDefault();
      const { dx, dy } = wheelPanDelta(e, el.clientHeight);
      onPan(dx, dy);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [el, onPan]);
  return setEl;
}
