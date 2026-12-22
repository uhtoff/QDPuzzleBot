import { afterEach, describe, expect, it, vi } from "vitest";
import type { MediaMark } from "../types";
import { topMarkAt } from "./canvasMath";
import { alphaAt, alphaState, isSolidAt, pieceIsSolid, requestAlphaSample, setAlphaStateForTest, type Sample } from "./pieceAlpha";

// 4x4, row-major, every pixel a different alpha so a transposed index is caught.
const sample: Sample = { w: 4, h: 4, alpha: Uint8ClampedArray.from([
  0, 10, 20, 30,
  40, 50, 60, 70,
  80, 90, 100, 110,
  120, 130, 140, 255,
]) };

describe("alphaAt", () => {
  it("maps the corners and centre to their pixels", () => {
    expect(alphaAt(sample, 0, 0)).toBe(0);
    expect(alphaAt(sample, 0.99, 0)).toBe(30);
    expect(alphaAt(sample, 0, 0.99)).toBe(120);
    expect(alphaAt(sample, 1, 1)).toBe(255); // the far edge clamps to the last pixel
    expect(alphaAt(sample, 0.5, 0.5)).toBe(100);
    expect(alphaAt(sample, 0.3, 0.6)).toBe(90); // col 1, row 2
  });
  it("calls alpha 16 or less see-through", () => {
    expect(isSolidAt(sample, 0, 0)).toBe(false);
    expect(isSolidAt(sample, 0.3, 0)).toBe(false); // alpha 10
    expect(isSolidAt(sample, 0.6, 0)).toBe(true); // alpha 20
  });
});

const piece = (id: number, x: number, y: number, rot = 0): MediaMark =>
  ({ id, kind: "piece", shape: { points: [[x, y]], media: id, w: 0.5, ar: 1, rot, locked: false }, style: {} }) as unknown as MediaMark;

// Board 1000x1000; pieces are 500x500. "Transparent top-left quadrant" for piece 2.
const clearTopLeft = (m: MediaMark, u: number, v: number) => !(m.id === 2 && u < 0.5 && v < 0.5);

describe("topMarkAt with see-through pieces", () => {
  const lower = piece(1, 0.5, 0.5), upper = piece(2, 0.5, 0.5);
  it("a click on the upper piece's transparent part picks the lower", () => {
    expect(topMarkAt([lower, upper], 1000, 1000, 350, 350, 1, clearTopLeft)?.id).toBe(1);
  });
  it("a click on its solid part picks the upper", () => {
    expect(topMarkAt([lower, upper], 1000, 1000, 650, 650, 1, clearTopLeft)?.id).toBe(2);
  });
  it("with no sample (everything solid) picks the upper, as before", () => {
    expect(topMarkAt([lower, upper], 1000, 1000, 350, 350, 1)?.id).toBe(2);
  });
  it("a click on the only piece's transparent part picks it: nothing is beneath to give way to", () => {
    expect(topMarkAt([upper], 1000, 1000, 350, 350, 1, clearTopLeft)?.id).toBe(2);
  });
  it("where every piece under the click is see-through, picks the topmost of them", () => {
    // Pieces 2 and 3 both clear in their top-left; 3 is above 2.
    const clear = (m: MediaMark, u: number, v: number) => !(m.id !== 1 && u < 0.5 && v < 0.5);
    const third = piece(3, 0.5, 0.5);
    expect(topMarkAt([upper, third], 1000, 1000, 350, 350, 1, clear)?.id).toBe(3);
    // A solid piece at the bottom of the same stack still wins over both.
    expect(topMarkAt([lower, upper, third], 1000, 1000, 350, 350, 1, clear)?.id).toBe(1);
  });
  it("a click outside every piece's box hits nothing", () => {
    expect(topMarkAt([piece(2, 0.25, 0.25)], 1000, 1000, 900, 900, 1, clearTopLeft)).toBeNull();
  });
  it("follows a rotated upper piece's own corner", () => {
    // Upper rotated 90deg about (500,500): its own top-left (u,v<.5) now sits at the
    // board's TOP-RIGHT quadrant (x>500,y<500). Board point (650,350) is that corner.
    const rot = piece(2, 0.5, 0.5, 90);
    expect(topMarkAt([lower, rot], 1000, 1000, 650, 350, 1, clearTopLeft)?.id).toBe(1);
    // The unrotated top-left of the board is now the piece's own bottom-left: solid.
    expect(topMarkAt([lower, rot], 1000, 1000, 350, 350, 1, clearTopLeft)?.id).toBe(2);
  });
});

describe("pieceIsSolid cache states", () => {
  const m = (media: number) => ({ id: 1, kind: "piece", shape: { points: [[0.5, 0.5]], media, w: 0.5, ar: 1 }, style: {} }) as unknown as MediaMark;
  it("is solid while missing or pending, and follows the sample once ready", () => {
    setAlphaStateForTest(51, "pending");
    expect(pieceIsSolid(m(51), 0, 0)).toBe(true);
    setAlphaStateForTest(51, sample);
    expect(pieceIsSolid(m(51), 0, 0)).toBe(false); // alpha 0
    expect(pieceIsSolid(m(51), 0.99, 0.99)).toBe(true);
    setAlphaStateForTest(51, undefined);
  });
});

describe("requestAlphaSample retry", () => {
  afterEach(() => { vi.unstubAllGlobals(); setAlphaStateForTest(77, undefined); });
  it("a failed attempt leaves nothing cached, and the next call tries again and stores a Sample", async () => {
    const fetchMock = vi.fn()
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValue({ ok: true, blob: async () => new Blob(["x"]) });
    vi.stubGlobal("fetch", fetchMock);
    const bitmap = { width: 2, height: 2, close: vi.fn() };
    vi.stubGlobal("createImageBitmap", vi.fn(async () => bitmap));
    const data = new Uint8ClampedArray(2 * 2 * 4);
    [0, 255, 0, 255].forEach((a, i) => { data[i * 4 + 3] = a; });
    vi.stubGlobal("OffscreenCanvas", class {
      getContext() { return { drawImage() {}, getImageData: () => ({ data }) }; }
    });
    await requestAlphaSample(77, "/x");
    expect(alphaState(77)).toBeUndefined();
    await requestAlphaSample(77, "/x");
    const s = alphaState(77);
    expect(typeof s).toBe("object");
    expect(Array.from((s as Sample).alpha)).toEqual([0, 255, 0, 255]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
