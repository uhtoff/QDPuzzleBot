import { describe, expect, it } from "vitest";
import { alphaFromRgba, alphaMapSize, cursorFor, sampleAlpha, scaledCtx, type AlphaMap } from "./load";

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
