import { initialPlacement, MIN_SCALE, promoteToBackground, setCrop } from "./geometry";
import type { Background, Crop, Layer, Point, Scene } from "./types";

export type OverlayState = {
  scene: Scene;
  selectedId: string | null;
  cropMode: boolean;
  /** The crop being adjusted in crop mode (source px of the selected layer); null outside it. */
  cropDraft: Crop | null;
  past: Scene[];
  future: Scene[];
  gestureStart: Scene | null;
  /** The copied layer's on-screen width: cropped width × scaleX, background px. */
  copiedSize: { w: number } | null;
  dirty: boolean;
  solo: { id: string; before: Record<string, boolean> } | null; // visibility before the solo, by id
};

export const initialOverlayState: OverlayState = {
  scene: { background: null, layers: [] },
  selectedId: null,
  cropMode: false,
  cropDraft: null,
  past: [],
  future: [],
  gestureStart: null,
  copiedSize: null,
  dirty: false,
  solo: null,
};

export type OverlayAction =
  | { type: "addImage"; id: string; label: string; srcW: number; srcH: number; w: number; h: number; at: Point }
  | { type: "select"; id: string | null }
  | { type: "beginGesture" }
  | { type: "endGesture" }
  | { type: "updateLayer"; id: string; patch: Partial<Layer> }
  | { type: "updateBackground"; patch: Partial<Pick<Background, "opacity" | "visible">> }
  | { type: "remove"; id: string }
  | { type: "toggleVisible"; id: string }
  | { type: "solo"; id: string } // id may be the background's id
  | { type: "reorder"; from: number; to: number } // indices into scene.layers (bottom → top)
  | { type: "promote"; id: string }
  | { type: "setCrop"; id: string; crop: Crop }
  | { type: "setCropMode"; on: boolean } // on: needs a selected layer; starts the draft from its crop
  | { type: "setCropDraft"; crop: Crop } // crop mode only
  | { type: "copySize" }
  | { type: "pasteSize" }
  | { type: "undo" }
  | { type: "redo" }
  | { type: "markSaved" };

const HISTORY_CAP = 100;

const pushPast = (past: Scene[], scene: Scene): Scene[] => [...past, scene].slice(-HISTORY_CAP);

/** Apply a scene change: one undo entry, unless a gesture is open (it records one at the end). */
function commit(s: OverlayState, scene: Scene, patch: Partial<OverlayState> = {}): OverlayState {
  if (scene === s.scene) return { ...s, ...patch };
  const next = { ...s, ...patch, scene, dirty: true };
  if (s.gestureStart) return next;
  return { ...next, past: pushPast(s.past, s.scene), future: [] };
}

const mapLayer = (scene: Scene, id: string, f: (l: Layer) => Layer): Scene =>
  scene.layers.some((l) => l.id === id)
    ? { ...scene, layers: scene.layers.map((l) => (l.id === id ? f(l) : l)) }
    : scene;

function solo(s: OverlayState, id: string): OverlayState {
  const { background, layers } = s.scene;
  if (s.solo?.id === id) {
    const { before } = s.solo;
    const scene: Scene = {
      background: background ? { ...background, visible: before[background.id] ?? background.visible } : null,
      layers: layers.map((l) => ({ ...l, visible: before[l.id] ?? l.visible })),
    };
    return commit(s, scene, { solo: null });
  }
  if (background?.id !== id && !layers.some((l) => l.id === id)) return s;
  const before = s.solo
    ? s.solo.before
    : Object.fromEntries([...(background ? [background] : []), ...layers].map((x) => [x.id, x.visible]));
  const scene: Scene = {
    background: background ? { ...background, visible: background.id === id } : null,
    layers: layers.map((l) => ({ ...l, visible: l.id === id })),
  };
  return commit(s, scene, { solo: { id, before } });
}

function travel(s: OverlayState, from: "past" | "future"): OverlayState {
  const src = s[from];
  if (src.length === 0) return s;
  const scene = src[src.length - 1];
  const rest = src.slice(0, -1);
  const exists = (id: string | null) =>
    id !== null && (scene.background?.id === id || scene.layers.some((l) => l.id === id));
  const history =
    from === "past"
      ? { past: rest, future: [...s.future, s.scene] }
      : { past: pushPast(s.past, s.scene), future: rest };
  return {
    ...s,
    ...history,
    scene,
    selectedId: exists(s.selectedId) ? s.selectedId : null,
    solo: null,
    gestureStart: null,
    dirty: true,
  };
}

/** Crop mode belongs to the selected layer: it ends when that layer is no
 *  longer selected or no longer exists. */
function endStaleCropMode(s: OverlayState): OverlayState {
  if (!s.cropMode) return s;
  if (s.scene.layers.some((l) => l.id === s.selectedId)) return s;
  return { ...s, cropMode: false, cropDraft: null };
}

export function overlayReducer(s: OverlayState, a: OverlayAction): OverlayState {
  return endStaleCropMode(reduce(s, a));
}

function reduce(s: OverlayState, a: OverlayAction): OverlayState {
  switch (a.type) {
    case "addImage": {
      const { background } = s.scene;
      if (!background) {
        const bg: Background = {
          id: a.id, label: a.label, srcW: a.srcW, srcH: a.srcH,
          crop: { x: 0, y: 0, w: a.srcW, h: a.srcH },
          flipX: false, w: a.w, h: a.h, opacity: 1, visible: true,
        };
        return commit(s, { ...s.scene, background: bg });
      }
      const layer: Layer = {
        id: a.id, label: a.label, srcW: a.srcW, srcH: a.srcH,
        ...initialPlacement(a.srcW, a.srcH, background, a.at),
        rot: 0, opacity: 1, blend: "normal",
        crop: { x: 0, y: 0, w: a.srcW, h: a.srcH },
        flipX: false, visible: true,
      };
      return commit(s, { ...s.scene, layers: [...s.scene.layers, layer] }, { selectedId: a.id });
    }
    case "select":
      if (a.id === s.selectedId) return s;
      return { ...s, selectedId: a.id, cropMode: false, cropDraft: null };
    case "beginGesture":
      return s.gestureStart ? s : { ...s, gestureStart: s.scene };
    case "endGesture": {
      if (!s.gestureStart) return s;
      const changed = s.gestureStart !== s.scene;
      return {
        ...s,
        gestureStart: null,
        ...(changed ? { past: pushPast(s.past, s.gestureStart), future: [] } : {}),
      };
    }
    case "updateLayer":
      return commit(s, mapLayer(s.scene, a.id, (l) => ({ ...l, ...a.patch })));
    case "updateBackground":
      return s.scene.background
        ? commit(s, { ...s.scene, background: { ...s.scene.background, ...a.patch } })
        : s;
    case "remove": {
      if (!s.scene.layers.some((l) => l.id === a.id)) return s;
      return commit(
        s,
        { ...s.scene, layers: s.scene.layers.filter((l) => l.id !== a.id) },
        { solo: null, selectedId: s.selectedId === a.id ? null : s.selectedId },
      );
    }
    case "toggleVisible": {
      const { background } = s.scene;
      const scene =
        background?.id === a.id
          ? { ...s.scene, background: { ...background, visible: !background.visible } }
          : mapLayer(s.scene, a.id, (l) => ({ ...l, visible: !l.visible }));
      return commit(s, scene, { solo: null });
    }
    case "solo":
      return solo(s, a.id);
    case "reorder": {
      const { layers } = s.scene;
      if (a.from === a.to || a.from < 0 || a.to < 0 || a.from >= layers.length || a.to >= layers.length) return s;
      const next = [...layers];
      const [moved] = next.splice(a.from, 1);
      next.splice(a.to, 0, moved);
      return commit(s, { ...s.scene, layers: next });
    }
    case "promote": {
      const scene = promoteToBackground(s.scene, a.id);
      return commit(s, scene, { selectedId: s.selectedId === a.id ? null : s.selectedId });
    }
    case "setCrop":
      return commit(s, mapLayer(s.scene, a.id, (l) => setCrop(l, a.crop)));
    case "setCropMode": {
      if (!a.on) return { ...s, cropMode: false, cropDraft: null };
      const l = s.scene.layers.find((x) => x.id === s.selectedId);
      return l ? { ...s, cropMode: true, cropDraft: { ...l.crop } } : s;
    }
    case "setCropDraft":
      return s.cropMode ? { ...s, cropDraft: { ...a.crop } } : s;
    case "copySize": {
      const l = s.scene.layers.find((x) => x.id === s.selectedId);
      return l ? { ...s, copiedSize: { w: l.crop.w * l.sx } } : s;
    }
    case "pasteSize": {
      if (!s.copiedSize || !s.selectedId) return s;
      const { w } = s.copiedSize;
      // Evenly, so the cropped width matches: a circle stays a circle.
      return commit(s, mapLayer(s.scene, s.selectedId, (l) => {
        const k = Math.max(MIN_SCALE, w / l.crop.w);
        return { ...l, sx: k, sy: k };
      }));
    }
    case "undo":
      return travel(s, "past");
    case "redo":
      return travel(s, "future");
    case "markSaved":
      return { ...s, dirty: false };
  }
}

/** Applying crop mode's draft to the selected layer: setCrop (one undo step),
 *  then leave crop mode (not history). Empty outside crop mode. */
export function applyCropActions(s: OverlayState): OverlayAction[] {
  if (!s.cropMode || !s.cropDraft || !s.selectedId) return [];
  return [
    { type: "setCrop", id: s.selectedId, crop: s.cropDraft },
    { type: "setCropMode", on: false },
  ];
}
