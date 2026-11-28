import { describe, expect, it } from "vitest";
import {
  applyCropActions, initialOverlayState, overlayReducer, type OverlayAction, type OverlayState,
} from "./state";

const run = (s: OverlayState, ...as: OverlayAction[]) => as.reduce(overlayReducer, s);
const add = (id: string, w = 300, h = 200): OverlayAction => ({
  type: "addImage", id, label: id, srcW: w, srcH: h, w, h, at: { x: 50, y: 60 },
});
const vis = (s: OverlayState) => ({
  bg: s.scene.background?.visible,
  ...Object.fromEntries(s.scene.layers.map((l) => [l.id, l.visible])),
});
const withABC = () => {
  let s = run(initialOverlayState, add("bg", 900, 600), add("A"), add("B"), add("C"));
  s = run(s, { type: "toggleVisible", id: "B" });
  return { ...s, past: [], future: [], solo: null, dirty: false };
};

describe("addImage", () => {
  it("first image becomes the background, the next a selected layer", () => {
    const s1 = run(initialOverlayState, add("bg", 900, 600));
    expect(s1.scene.background).toMatchObject({
      id: "bg", srcW: 900, srcH: 600, w: 900, h: 600, opacity: 1, visible: true, flipX: false,
      crop: { x: 0, y: 0, w: 900, h: 600 },
    });
    expect(s1.scene.layers).toEqual([]);
    const s2 = overlayReducer(s1, add("L"));
    expect(s2.scene.layers).toHaveLength(1);
    expect(s2.scene.layers[0]).toMatchObject({
      id: "L", cx: 50, cy: 60, rot: 0, opacity: 1, blend: "normal", flipX: false, visible: true,
      crop: { x: 0, y: 0, w: 300, h: 200 },
    });
    expect(s2.selectedId).toBe("L");
  });
});

describe("history", () => {
  it("a 20-step gesture is one undo entry and redoes back", () => {
    const s0 = run(initialOverlayState, add("bg", 900, 600), add("L"));
    let s = run(s0, { type: "beginGesture" });
    for (let i = 1; i <= 20; i++) s = overlayReducer(s, { type: "updateLayer", id: "L", patch: { cx: i } });
    s = run(s, { type: "endGesture" });
    expect(s.past.length).toBe(s0.past.length + 1);
    const undone = overlayReducer(s, { type: "undo" });
    expect(undone.scene.layers[0].cx).toBe(50);
    const redone = overlayReducer(undone, { type: "redo" });
    expect(redone.scene.layers[0].cx).toBe(20);
  });

  it("a gesture that changes nothing pushes no entry", () => {
    const s0 = run(initialOverlayState, add("bg"));
    const s = run(s0, { type: "beginGesture" }, { type: "endGesture" });
    expect(s.past).toEqual(s0.past);
  });

  it("a new change clears redo", () => {
    let s = run(initialOverlayState, add("bg"), add("L"), { type: "updateLayer", id: "L", patch: { cx: 1 } });
    s = run(s, { type: "undo" });
    expect(s.future).toHaveLength(1);
    s = run(s, { type: "updateLayer", id: "L", patch: { cx: 2 } });
    expect(s.future).toEqual([]);
  });

  it("caps history at 100", () => {
    let s = run(initialOverlayState, add("bg"), add("L"));
    for (let i = 0; i < 150; i++) s = overlayReducer(s, { type: "updateLayer", id: "L", patch: { cx: i } });
    expect(s.past).toHaveLength(100);
  });

  it("undo restores the selection check, clears solo, and marks dirty", () => {
    let s = run(initialOverlayState, add("bg"), add("L"));
    s = { ...s, dirty: false };
    s = overlayReducer(s, { type: "undo" }); // undoes adding L
    expect(s.scene.layers).toEqual([]);
    expect(s.selectedId).toBeNull();
    expect(s.dirty).toBe(true);
  });
});

describe("dirty", () => {
  it("set by updateLayer, cleared by markSaved, untouched by select", () => {
    let s = run(initialOverlayState, add("bg"), add("L"), { type: "markSaved" });
    expect(s.dirty).toBe(false);
    s = overlayReducer(s, { type: "select", id: null });
    expect(s.dirty).toBe(false);
    s = overlayReducer(s, { type: "updateLayer", id: "L", patch: { opacity: 0.5 } });
    expect(s.dirty).toBe(true);
    expect(overlayReducer(s, { type: "markSaved" }).dirty).toBe(false);
  });
});

describe("copy/paste size", () => {
  it("copies A's on-screen width onto B, scaling B evenly", () => {
    let s = run(initialOverlayState, add("bg", 900, 600), add("A", 100, 100), add("B", 400, 300));
    s = run(
      s,
      { type: "updateLayer", id: "A", patch: { sx: 0.5, sy: 0.5 } },
      { type: "updateLayer", id: "B", patch: { sx: 1, sy: 2 } },
      { type: "select", id: "A" },
      { type: "copySize" },
    );
    expect(s.copiedSize).toEqual({ w: 50 });
    const before = s.past.length;
    s = run(s, { type: "select", id: "B" }, { type: "pasteSize" });
    const B = s.scene.layers.find((l) => l.id === "B")!;
    expect([B.sx, B.sy]).toEqual([0.125, 0.125]);
    expect(B.crop.w * B.sx).toBe(50);
    expect(s.past.length).toBe(before + 1);
  });

  it("copies the cropped width times scaleX", () => {
    let s = run(initialOverlayState, add("bg", 900, 600), add("A", 100, 100));
    s = run(
      s,
      { type: "setCrop", id: "A", crop: { x: 10, y: 0, w: 60, h: 100 } },
      { type: "updateLayer", id: "A", patch: { sx: 2, sy: 3 } },
      { type: "copySize" },
    );
    expect(s.copiedSize).toEqual({ w: 120 });
  });

  it("pasting never goes below the minimum scale", () => {
    let s = run(initialOverlayState, add("bg", 900, 600), add("A", 100, 100), add("B", 100000, 100));
    s = run(
      s,
      { type: "updateLayer", id: "A", patch: { sx: 0.1, sy: 0.1 } },
      { type: "select", id: "A" }, { type: "copySize" },
      { type: "select", id: "B" }, { type: "pasteSize" },
    );
    const B = s.scene.layers.find((l) => l.id === "B")!;
    expect([B.sx, B.sy]).toEqual([0.01, 0.01]);
  });

  it("paste with nothing copied, or nothing selected, is a no-op", () => {
    let s = run(initialOverlayState, add("bg", 900, 600), add("A", 100, 100));
    expect(overlayReducer(s, { type: "pasteSize" })).toBe(s);
    s = run(s, { type: "copySize" }, { type: "select", id: null });
    expect(s.copiedSize).not.toBeNull();
    expect(overlayReducer(s, { type: "pasteSize" })).toBe(s);
  });
});

describe("remove / reorder / background", () => {
  it("removing the selected layer clears selection; background id is a no-op", () => {
    let s = run(initialOverlayState, add("bg"), add("L"));
    s = overlayReducer(s, { type: "remove", id: "bg" });
    expect(s.scene.background?.id).toBe("bg");
    s = overlayReducer(s, { type: "remove", id: "L" });
    expect(s.scene.layers).toEqual([]);
    expect(s.selectedId).toBeNull();
  });

  it("reorders by index, bottom to top", () => {
    const s = run(withABC(), { type: "reorder", from: 0, to: 2 });
    expect(s.scene.layers.map((l) => l.id)).toEqual(["B", "C", "A"]);
  });

  it("updateBackground patches opacity", () => {
    const s = run(initialOverlayState, add("bg"), { type: "updateBackground", patch: { opacity: 0.4 } });
    expect(s.scene.background?.opacity).toBe(0.4);
  });

  it("promote makes the layer the background and deselects it", () => {
    let s = run(initialOverlayState, add("bg", 900, 600), add("L"));
    s = overlayReducer(s, { type: "promote", id: "L" });
    expect(s.scene.background?.id).toBe("L");
    expect(s.selectedId).toBeNull();
  });

  it("setCrop delegates to geometry", () => {
    let s = run(initialOverlayState, add("bg", 900, 600), add("L"));
    s = overlayReducer(s, { type: "setCrop", id: "L", crop: { x: 0, y: 0, w: 100, h: 100 } });
    expect(s.scene.layers[0].crop).toEqual({ x: 0, y: 0, w: 100, h: 100 });
  });
});

describe("solo", () => {
  it("solo B shows only B; solo B again restores", () => {
    let s = run(withABC(), { type: "solo", id: "B" });
    expect(vis(s)).toEqual({ bg: false, A: false, B: true, C: false });
    s = overlayReducer(s, { type: "solo", id: "B" });
    expect(vis(s)).toEqual({ bg: true, A: true, B: false, C: true });
    expect(s.solo).toBeNull();
  });

  it("solo of another id keeps the original before-state", () => {
    let s = run(withABC(), { type: "solo", id: "A" }, { type: "solo", id: "C" });
    expect(vis(s)).toEqual({ bg: false, A: false, B: false, C: true });
    s = overlayReducer(s, { type: "solo", id: "C" });
    expect(vis(s)).toEqual({ bg: true, A: true, B: false, C: true });
  });

  it("solo of the background shows only the background", () => {
    const s = run(withABC(), { type: "solo", id: "bg" });
    expect(vis(s)).toEqual({ bg: true, A: false, B: false, C: false });
  });

  it("toggleVisible after solo clears solo without restoring", () => {
    const s = run(withABC(), { type: "solo", id: "A" }, { type: "toggleVisible", id: "C" });
    expect(s.solo).toBeNull();
    expect(vis(s)).toEqual({ bg: false, A: true, B: false, C: true });
  });

  it("solo is one undo entry", () => {
    const s0 = withABC();
    const s = run(s0, { type: "solo", id: "B" }, { type: "undo" });
    expect(vis(s)).toEqual(vis(s0));
    expect(s.solo).toBeNull();
  });
});

describe("crop mode", () => {
  const withL = () => run(initialOverlayState, add("bg", 900, 600), add("L"), add("M"), { type: "select", id: "L" });

  it("entering starts the draft from the selected layer's crop, without history", () => {
    const s0 = run(withL(), { type: "setCrop", id: "L", crop: { x: 10, y: 20, w: 100, h: 50 } });
    const s = run(s0, { type: "setCropMode", on: true });
    expect(s.cropMode).toBe(true);
    expect(s.cropDraft).toEqual({ x: 10, y: 20, w: 100, h: 50 });
    expect(s.past).toBe(s0.past);
  });

  it("cannot be entered with nothing selected", () => {
    const s = run(withL(), { type: "select", id: null }, { type: "setCropMode", on: true });
    expect(s.cropMode).toBe(false);
    expect(s.cropDraft).toBeNull();
  });

  it("the draft changes only in crop mode and never touches the scene", () => {
    const crop = { x: 1, y: 2, w: 3, h: 4 };
    const s0 = withL();
    expect(run(s0, { type: "setCropDraft", crop }).cropDraft).toBeNull();
    const s = run(s0, { type: "setCropMode", on: true }, { type: "setCropDraft", crop });
    expect(s.cropDraft).toEqual(crop);
    expect(s.scene).toBe(s0.scene);
  });

  it("leaving drops the draft and leaves the layer's crop as it was (cancel)", () => {
    const s0 = withL();
    const s = run(
      s0,
      { type: "setCropMode", on: true },
      { type: "setCropDraft", crop: { x: 1, y: 2, w: 3, h: 4 } },
      { type: "setCropMode", on: false },
    );
    expect(s.cropMode).toBe(false);
    expect(s.cropDraft).toBeNull();
    expect(s.scene).toBe(s0.scene);
  });

  it("applying is setCrop with the draft then leaving: one undo step", () => {
    const s0 = withL();
    let s = run(s0, { type: "setCropMode", on: true }, { type: "setCropDraft", crop: { x: 0, y: 0, w: 150, h: 200 } });
    s = run(s, ...applyCropActions(s));
    expect(s).toMatchObject({ cropMode: false, cropDraft: null });
    expect(s.scene.layers.find((l) => l.id === "L")!.crop).toEqual({ x: 0, y: 0, w: 150, h: 200 });
    expect(s.past).toHaveLength(s0.past.length + 1);
    expect(run(s, { type: "undo" }).scene).toEqual(s0.scene);
  });

  it("applying outside crop mode does nothing", () => {
    expect(applyCropActions(withL())).toEqual([]);
  });

  it("ends when another layer is selected, but not on re-selecting the same one", () => {
    const s = run(withL(), { type: "setCropMode", on: true });
    expect(run(s, { type: "select", id: "L" }).cropMode).toBe(true);
    const t = run(s, { type: "select", id: "M" });
    expect(t.cropMode).toBe(false);
    expect(t.cropDraft).toBeNull();
  });

  it("ends when the layer is removed or promoted, but not when another is", () => {
    const s = run(withL(), { type: "setCropMode", on: true });
    expect(run(s, { type: "remove", id: "M" }).cropMode).toBe(true);
    expect(run(s, { type: "remove", id: "L" })).toMatchObject({ cropMode: false, cropDraft: null });
    expect(run(s, { type: "promote", id: "L" })).toMatchObject({ cropMode: false, cropDraft: null });
  });

  it("ends when undo takes the layer away", () => {
    const s0 = run(initialOverlayState, add("bg", 900, 600));
    const s = run(s0, add("L"), { type: "setCropMode", on: true }, { type: "undo" });
    expect(s).toMatchObject({ cropMode: false, cropDraft: null, selectedId: null });
  });
});
