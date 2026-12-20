import { describe, expect, it } from "vitest";
import {
  controlKeyAction, cursorFor, keyScope, loadPiecesWith, pieceMediaIds, modifierAction, movedPastSlop, releaseClick, releaseSource, scaledCtx,
  strayControlsFocus,
} from "./load";

describe("click chain", () => {
  const at = (x: number, y: number) => ({ x, y });
  it("movedPastSlop is true only beyond 3 screen px", () => {
    expect(movedPastSlop(at(10, 10), at(13, 10))).toBe(false);
    expect(movedPastSlop(at(10, 10), at(12, 12))).toBe(false); // 2.83
    expect(movedPastSlop(at(10, 10), at(13, 11))).toBe(true); // 3.16
  });
  it("a click on the same spot (within 3 px) as the last click is a repeat", () => {
    const first = releaseClick(null, at(50, 50), false);
    expect(first).toEqual({ kind: "click", last: at(50, 50) });
    const second = releaseClick(first.last, at(52, 51), false);
    expect(second).toEqual({ kind: "repeat", last: at(52, 51) });
  });
  it("a click more than 3 px from the last click starts over", () => {
    expect(releaseClick(at(50, 50), at(54, 50), false)).toEqual({ kind: "click", last: at(54, 50) });
  });
  it("a drag is not a click and breaks the chain", () => {
    const dragged = releaseClick(at(50, 50), at(50, 50), true);
    expect(dragged).toEqual({ kind: "drag", last: null });
    expect(releaseClick(dragged.last, at(50, 50), false).kind).toBe("click");
  });
});

describe("scaledCtx", () => {
  it("pre-multiplies setTransform and passes everything else through", () => {
    const calls: unknown[][] = [];
    const real = {
      lineWidth: 1,
      setTransform(...a: number[]) { calls.push(["setTransform", ...a]); },
      fillRect(...a: number[]) { calls.push(["fillRect", ...a]); },
    };
    const c = scaledCtx(real, 2);
    c.setTransform(1, 0, 0, 3, 5, 7);
    c.fillRect(1, 2, 3, 4);
    c.lineWidth = 4;
    expect(calls).toEqual([["setTransform", 2, 0, 0, 6, 10, 14], ["fillRect", 1, 2, 3, 4]]);
    expect(real.lineWidth).toBe(4);
    expect(c.lineWidth).toBe(4);
  });
});

describe("cursorFor", () => {
  it("maps handles to cursors, following the on-screen direction", () => {
    expect(cursorFor(null, 0)).toBe("default");
    expect(cursorFor("body", 0)).toBe("move");
    expect(cursorFor("rotate", 0)).toBe("grab");
    expect(cursorFor("e", 0)).toBe("ew-resize");
    expect(cursorFor("w", 180)).toBe("ew-resize");
    expect(cursorFor("se", 45)).toBe("nwse-resize");
    expect(cursorFor("s", 90)).toBe("ns-resize");
    expect(cursorFor("ne", -45)).toBe("nesw-resize");
    // A layer rotated 90°: its east handle points down the screen.
    expect(cursorFor("e", 90)).toBe("ns-resize");
  });
});

// A fake element: tag, attributes, parent. closest() understands the simple
// selectors keyScope uses: `tag`, `[attr]`, `[attr=value]`, `tag[attr]`.
type Fake = {
  tagName: string;
  attrs: Record<string, string>;
  parent: Fake | null;
  isContentEditable?: boolean;
  closest: (sel: string) => Fake | null;
  contains: (o: unknown) => boolean;
};
function matches(el: Fake, sel: string): boolean {
  const m = /^([a-z]*)(?:\[([a-z-]+)(?:=([a-z-]+))?\])?$/.exec(sel.trim());
  if (!m) throw new Error(`unsupported selector ${sel}`);
  const [, tag, attr, value] = m;
  if (tag && el.tagName.toLowerCase() !== tag) return false;
  if (attr && !(attr in el.attrs)) return false;
  if (attr && value !== undefined && el.attrs[attr] !== value) return false;
  return true;
}
function fake(tagName: string, attrs: Record<string, string> = {}, parent: Fake | null = null): Fake {
  const el: Fake = {
    tagName, attrs, parent,
    closest(sel) {
      for (let e: Fake | null = el; e; e = e.parent) if (sel.split(",").some((s) => matches(e!, s))) return e;
      return null;
    },
    contains(o) {
      for (let e = o as Fake | null; e; e = e.parent) if (e === el) return true;
      return false;
    },
  };
  return el;
}

describe("keyScope", () => {
  const body = fake("BODY");
  const dialog = fake("SECTION", { role: "dialog" }, body);
  const editor = fake("DIV", {}, dialog);
  const canvas = fake("DIV", { "data-overlay-canvas": "" }, editor);
  const sidebar = fake("DIV", { "data-overlay-controls": "" }, editor);
  const plain = fake("DIV", {}, editor);

  it("hands every key to the editor on the canvas area and on body", () => {
    expect(keyScope(canvas, editor)).toBe("canvas");
    expect(keyScope(fake("CANVAS", {}, canvas), editor)).toBe("canvas");
    expect(keyScope(body, editor)).toBe("canvas");
    expect(keyScope(null, editor)).toBe("canvas");
  });
  it("leaves focused controls alone", () => {
    expect(keyScope(fake("DIV", { role: "slider" }, sidebar), editor)).toBe("control");
    expect(keyScope(fake("DIV", { role: "slider" }, plain), editor)).toBe("control");
    expect(keyScope(fake("BUTTON", {}, editor), editor)).toBe("control");
    expect(keyScope(fake("SPAN", {}, fake("BUTTON", {}, editor)), editor)).toBe("control");
    expect(keyScope(fake("DIV", { role: "button", tabindex: "0" }, editor), editor)).toBe("control");
    expect(keyScope(fake("DIV", {}, sidebar), editor)).toBe("control");
  });
  it("treats text fields as text, not shortcuts", () => {
    expect(keyScope(fake("INPUT", {}, sidebar), editor)).toBe("text");
    expect(keyScope(fake("TEXTAREA", {}, editor), editor)).toBe("text");
    const ce = fake("DIV", {}, editor);
    ce.isContentEditable = true;
    expect(keyScope(ce, editor)).toBe("text");
  });
  it("an input that isn't typed into is a control, not a text field", () => {
    // Mantine's SegmentedControl (the blend mode) leaves focus on a radio input.
    const input = (type: string) => Object.assign(fake("INPUT", {}, sidebar), { type });
    expect(keyScope(input("radio"), editor)).toBe("control");
    expect(keyScope(input("checkbox"), editor)).toBe("control");
    expect(keyScope(input("range"), editor)).toBe("control");
    expect(keyScope(input("text"), editor)).toBe("text");
    expect(keyScope(input("number"), editor)).toBe("text");
  });
  it("a plain element of the editor's dialog is 'page'", () => {
    expect(keyScope(plain, editor)).toBe("page");
    expect(keyScope(dialog, editor)).toBe("page");
  });
  it("anything inside another dialog is 'elsewhere'", () => {
    const other = fake("SECTION", { role: "dialog" }, body);
    expect(keyScope(fake("BUTTON", {}, other), editor)).toBe("elsewhere");
    expect(keyScope(other, editor)).toBe("elsewhere");
  });
});

describe("strayControlsFocus", () => {
  const body = fake("BODY");
  const dialog = fake("SECTION", { role: "dialog" }, body);
  const editor = fake("DIV", {}, dialog);
  const canvas = fake("DIV", { "data-overlay-canvas": "" }, editor);
  const sidebar = fake("DIV", { "data-overlay-controls": "" }, editor);
  const scroller = fake("DIV", {}, sidebar); // the sidebar's scrollable box

  it("is true for a plain element of the controls (a scroll box a row click focused)", () => {
    expect(keyScope(scroller, editor)).toBe("control"); // why the keys stopped working
    expect(strayControlsFocus(scroller)).toBe(true);
    expect(strayControlsFocus(sidebar)).toBe(true);
  });
  it("is false for a real control or text field, which keep their keys", () => {
    expect(strayControlsFocus(fake("BUTTON", {}, scroller))).toBe(false);
    expect(strayControlsFocus(fake("SPAN", {}, fake("BUTTON", {}, scroller)))).toBe(false);
    expect(strayControlsFocus(fake("DIV", { role: "slider" }, scroller))).toBe(false);
    expect(strayControlsFocus(fake("DIV", { role: "checkbox" }, scroller))).toBe(false);
    expect(strayControlsFocus(fake("INPUT", {}, scroller))).toBe(false);
    expect(strayControlsFocus(fake("TEXTAREA", {}, scroller))).toBe(false);
    const ce = fake("DIV", {}, scroller);
    ce.isContentEditable = true;
    expect(strayControlsFocus(ce)).toBe(false);
  });
  it("is false outside the controls", () => {
    expect(strayControlsFocus(canvas)).toBe(false);
    expect(strayControlsFocus(dialog)).toBe(false);
    expect(strayControlsFocus(body)).toBe(false);
    expect(strayControlsFocus(null)).toBe(false);
  });
});

describe("shortcuts on a focused control", () => {
  const key = (k: string, mods: Partial<Record<"ctrlKey" | "metaKey" | "altKey" | "shiftKey", boolean>> = {}) => ({
    key: k, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...mods,
  });
  const idle = { cropMode: false, selectedId: null };
  const selected = { cropMode: false, selectedId: "L" };
  const cropping = { cropMode: true, selectedId: "L" };

  it("undo, redo and copy stay the editor's, with Ctrl or ⌘", () => {
    for (const mod of ["ctrlKey", "metaKey"] as const) {
      expect(controlKeyAction(key("z", { [mod]: true }), selected)).toBe("undo");
      expect(controlKeyAction(key("Z", { [mod]: true, shiftKey: true }), selected)).toBe("redo");
      expect(controlKeyAction(key("y", { [mod]: true }), idle)).toBe("redo");
      expect(controlKeyAction(key("c", { [mod]: true }), idle)).toBe("copy");
    }
  });
  it("leaves the control's own keys and other chords alone", () => {
    for (const k of ["ArrowLeft", " ", "Enter", "Tab", "Delete", "z", "c", "1", "["]) {
      expect(controlKeyAction(key(k), selected)).toBeNull();
    }
    expect(controlKeyAction(key("z", { ctrlKey: true, altKey: true }), selected)).toBeNull();
    expect(controlKeyAction(key("y", { ctrlKey: true, shiftKey: true }), selected)).toBeNull();
    expect(controlKeyAction(key("C", { ctrlKey: true, shiftKey: true }), selected)).toBeNull();
    expect(controlKeyAction(key("v", { ctrlKey: true }), selected)).toBeNull();
  });
  it("Esc cancels crop, else deselects, else is the modal's", () => {
    expect(controlKeyAction(key("Escape"), cropping)).toBe("cancelCrop");
    expect(controlKeyAction(key("Escape"), selected)).toBe("deselect");
    expect(controlKeyAction(key("Escape"), idle)).toBeNull();
    expect(controlKeyAction(key("Escape", { ctrlKey: true }), selected)).toBeNull();
    expect(controlKeyAction(key("Escape", { altKey: true }), cropping)).toBeNull();
  });
  it("modifierAction is the same Ctrl/⌘ rule the canvas uses", () => {
    expect(modifierAction(key("z", { metaKey: true }))).toBe("undo");
    expect(modifierAction(key("z"))).toBeNull();
    expect(modifierAction(key("Escape"))).toBeNull();
  });
});

describe("releaseSource", () => {
  it("closes a bitmap and empties a canvas, each its own way", () => {
    let closed = 0;
    const bitmap = { width: 800, height: 600, close: () => { closed++; } };
    const canvas = { width: 800, height: 600 };
    releaseSource(bitmap as unknown as CanvasImageSource);
    releaseSource(canvas as unknown as CanvasImageSource);
    expect(closed).toBe(1);
    expect(bitmap.width).toBe(800); // a bitmap's size is read-only; close() frees it
    expect([canvas.width, canvas.height]).toEqual([0, 0]);
  });
});

describe("piece sources for a flatten", () => {
  const piece = (id: number, media: number) => ({
    id, kind: "piece", style: {}, shape: { points: [[0.5, 0.5]], media, w: 0.2, ar: 1, rot: 0, locked: false },
  }) as unknown as import("../../types").MediaMark;
  const stroke = { id: 5, kind: "pen", style: {}, shape: { points: [[0, 0], [1, 1]] } } as unknown as import("../../types").MediaMark;

  it("lists each piece's media once, ignoring strokes", () => {
    expect(pieceMediaIds([piece(1, 11), stroke, piece(2, 22), piece(3, 11)])).toEqual([11, 22]);
  });
  it("maps each media id to its own source (a swap would show)", async () => {
    const srcs: Record<number, CanvasImageSource> = {
      11: { n: "A" } as unknown as CanvasImageSource, 22: { n: "B" } as unknown as CanvasImageSource,
    };
    const m = await loadPiecesWith([piece(1, 11), piece(2, 22)], async (id) => srcs[id]);
    expect(m.size).toBe(2);
    expect(m.get(11)).toBe(srcs[11]);
    expect(m.get(22)).toBe(srcs[22]);
  });
  it("leaves out a source that fails to load", async () => {
    const m = await loadPiecesWith([piece(1, 11), piece(2, 22)], async (id) => {
      if (id === 11) throw new Error("x");
      return {} as CanvasImageSource;
    });
    expect([...m.keys()]).toEqual([22]);
  });
});
