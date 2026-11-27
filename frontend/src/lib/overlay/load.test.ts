import { describe, expect, it } from "vitest";
import {
  alphaFromRgba, alphaMapSize, controlKeyAction, cursorFor, keyScope, modifierAction, sampleAlpha, scaledCtx, type AlphaMap,
} from "./load";

describe("alphaMapSize", () => {
  it("caps the longest side and keeps the aspect", () => {
    expect(alphaMapSize(4000, 2000)).toEqual({ w: 1024, h: 512 });
    expect(alphaMapSize(1000, 3000)).toEqual({ w: 341, h: 1024 });
  });
  it("never enlarges and never goes below 1", () => {
    expect(alphaMapSize(300, 200)).toEqual({ w: 300, h: 200 });
    expect(alphaMapSize(100000, 1)).toEqual({ w: 1024, h: 1 });
  });
});

describe("alphaFromRgba", () => {
  it("takes every fourth byte in pixel order", () => {
    const rgba = [1, 2, 3, 10, 4, 5, 6, 20, 7, 8, 9, 30];
    expect(Array.from(alphaFromRgba(rgba, 3, 1))).toEqual([10, 20, 30]);
  });
});

describe("sampleAlpha", () => {
  // 2×2 map of a 200×100 source: quadrants 1 2 / 3 4.
  const map: AlphaMap = { w: 2, h: 2, srcW: 200, srcH: 100, data: new Uint8Array([1, 2, 3, 4]) };
  it("maps source px proportionally onto the map", () => {
    expect(sampleAlpha(map, 0, 0)).toBe(1);
    expect(sampleAlpha(map, 150, 10)).toBe(2);
    expect(sampleAlpha(map, 10, 60)).toBe(3);
    expect(sampleAlpha(map, 199.9, 99.9)).toBe(4);
  });
  it("is 0 outside [0, srcW) × [0, srcH), including the far edge", () => {
    expect(sampleAlpha(map, 200, 50)).toBe(0);
    expect(sampleAlpha(map, 50, 100)).toBe(0);
    expect(sampleAlpha(map, -0.1, 50)).toBe(0);
    expect(sampleAlpha(map, 50, -1)).toBe(0);
    expect(sampleAlpha(map, NaN, 50)).toBe(0);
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
