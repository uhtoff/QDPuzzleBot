import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api";
import {
  copyPng, EXPORT_SCALE_MAX, exportCheck, exportScale, JPEG_QUALITY, renderExport, uploadSharpest,
  type ExportFormat,
} from "./output";
import { exportBounds, MAX_AREA, MAX_SIDE } from "./geometry";
import type { Background, Layer, Scene } from "./types";

function mk(p: Partial<Layer> = {}): Layer {
  return {
    id: "l",
    label: "l",
    srcW: 100,
    srcH: 50,
    cx: 0,
    cy: 0,
    sx: 1,
    sy: 1,
    rot: 0,
    opacity: 1,
    blend: "normal",
    crop: { x: 0, y: 0, w: 100, h: 50 },
    flipX: false,
    visible: true,
    ...p,
  };
}
const bg: Background = {
  id: "bg",
  label: "bg",
  srcW: 200,
  srcH: 100,
  crop: { x: 0, y: 0, w: 200, h: 100 },
  flipX: false,
  w: 200,
  h: 100,
  opacity: 1,
  visible: true,
};

describe("exportCheck", () => {
  it("is ok with exportBounds when within limits", () => {
    const scene: Scene = { background: bg, layers: [mk({ cx: 100, cy: 50 })] };
    expect(exportCheck(scene)).toEqual({ ok: true, bounds: exportBounds(scene), scale: 1 });
  });

  it("carries the export scale of the visible layers", () => {
    const scene: Scene = { background: bg, layers: [mk({ cx: 100, cy: 50, sx: 0.5, sy: 0.5 })] };
    expect(exportCheck(scene)).toEqual({ ok: true, bounds: exportBounds(scene), scale: 2 });
  });

  it("refuses an oversize export naming the furthest layers only", () => {
    const scene: Scene = {
      background: bg,
      layers: [
        mk({ id: "a", label: "near", cx: 100, cy: 50 }),
        mk({ id: "b", label: "far", cx: 20000, cy: 50 }),
        mk({ id: "c", label: "farther", cx: 30000, cy: 50, visible: false }),
      ],
    };
    const r = exportCheck(scene);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.message).toContain("Too large to save (20050×100)");
    expect(r.message).toContain("far");
    expect(r.message).not.toContain("near");
    expect(r.message).not.toContain("farther");
  });

  it("lists up to 3 labels, furthest first", () => {
    const layers = [1, 2, 3, 4].map((i) =>
      mk({ id: `l${i}`, label: `L${i}`, cx: 17000 + i * 1000, cy: 50 }),
    );
    const scene: Scene = { background: bg, layers: [layers[1], layers[3], layers[0], layers[2]] };
    const r = exportCheck(scene);
    if (r.ok) throw new Error("expected refusal");
    expect(r.message).toMatch(/: L4, L3, L2$/);
  });

  it("reports nothing to save for an empty scene", () => {
    expect(exportCheck({ background: null, layers: [] })).toEqual({
      ok: false,
      message: "Nothing to save",
    });
  });
});

describe("exportScale", () => {
  const b = { x: 0, y: 0, w: 200, h: 100 };
  const at = (...layers: Layer[]) => exportScale({ background: bg, layers }, b);

  it("is 1 / the smallest scale of the most-shrunk layer", () => {
    expect(at(mk({ sx: 0.25, sy: 0.25 }))).toBe(4);
    expect(at(mk({ sx: 1, sy: 0.5 }), mk({ sx: 0.8, sy: 0.8 }))).toBe(2);
  });

  it("is capped at EXPORT_SCALE_MAX", () => {
    expect(EXPORT_SCALE_MAX).toBe(4);
    expect(at(mk({ sx: 0.5, sy: 0.2 }))).toBe(4); // 5, capped
  });

  it("is never below 1", () => {
    expect(at(mk({ sx: 1, sy: 1 }), mk({ sx: 3, sy: 2 }))).toBe(1);
    expect(at()).toBe(1);
  });

  it("ignores hidden layers", () => {
    expect(at(mk({ sx: 1, sy: 1 }), mk({ sx: 0.25, sy: 0.25, visible: false }))).toBe(1);
  });

  it("is reduced until the scaled bounds fit the canvas limits, never below 1", () => {
    const scene: Scene = { background: bg, layers: [mk({ sx: 0.25, sy: 0.25 })] };
    const wide = { x: 0, y: 0, w: 10000, h: 100 };
    const s = exportScale(scene, wide);
    expect(s).toBeCloseTo(16384 / 10000, 9);
    expect(Math.ceil(wide.w * s)).toBeLessThanOrEqual(16384);
    // By area: 8000×8000 at 4× would be 1024 Mpx; 100 Mpx allows 1.25×.
    expect(exportScale(scene, { x: 0, y: 0, w: 8000, h: 8000 })).toBeCloseTo(1.25, 9);
    expect(exportScale(scene, { x: 0, y: 0, w: 16384, h: 100 })).toBe(1);
  });

  it("fits awkward bounds after rounding up, at the largest scale that does", () => {
    const scene: Scene = { background: bg, layers: [mk({ sx: 0.25, sy: 0.25 })] };
    const w = 5265;
    const h = 13441;
    const s = exportScale(scene, { x: 0, y: 0, w, h });
    const closed = Math.min(4, MAX_SIDE / w, MAX_SIDE / h, Math.sqrt(MAX_AREA / (w * h)));
    expect(Math.ceil(w * s) * Math.ceil(h * s)).toBeLessThanOrEqual(MAX_AREA);
    expect(Math.ceil(w * s)).toBeLessThanOrEqual(MAX_SIDE);
    expect(Math.ceil(h * s)).toBeLessThanOrEqual(MAX_SIDE);
    // The largest such scale: a hair more no longer fits.
    const t = s + 1e-9;
    expect(Math.ceil(w * t) * Math.ceil(h * t)).toBeGreaterThan(MAX_AREA);
    // Rounding both sides up costs ~(w + h)·s px of area, so the best fit sits
    // ~1.3e-4 below the closed form here; 1e-6 is not reachable for this case.
    expect(s).toBeLessThan(closed);
    expect(closed - s).toBeLessThan(2e-4);
  });
});

describe("copyPng", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });
  const stubClipboard = (write: (items: unknown[]) => Promise<void>) => {
    vi.stubGlobal("ClipboardItem", class { constructor(public data: Record<string, unknown>) {} });
    vi.stubGlobal("navigator", { clipboard: { write: vi.fn(write) } });
    return (globalThis.navigator as unknown as { clipboard: { write: ReturnType<typeof vi.fn> } }).clipboard.write;
  };

  it("starts the clipboard write at once with a PNG still rendering", async () => {
    let resolve!: (b: Blob) => void;
    const png = new Promise<Blob>((r) => (resolve = r));
    const write = stubClipboard(async (items) => {
      await (items[0] as { data: Record<string, Promise<Blob>> }).data["image/png"];
    });
    const result = copyPng(png);
    // Synchronously, in the caller's gesture: before the PNG exists.
    expect(write).toHaveBeenCalledTimes(1);
    expect((write.mock.calls[0][0] as { data: Record<string, unknown> }[])[0].data["image/png"]).toBe(png);
    resolve(new Blob(["x"]));
    await expect(result).resolves.toBe("copied");
  });
  it("never throws: a failed render or a refusing clipboard is 'unsupported'", async () => {
    stubClipboard(async (items) => {
      await (items[0] as { data: Record<string, Promise<Blob>> }).data["image/png"];
    });
    await expect(copyPng(Promise.reject(new Error("render")))).resolves.toBe("unsupported");
    stubClipboard(() => Promise.reject(new Error("denied")));
    await expect(copyPng(new Blob(["x"]))).resolves.toBe("unsupported");
    vi.stubGlobal("ClipboardItem", undefined);
    await expect(copyPng(new Blob(["x"]))).resolves.toBe("unsupported");
  });
});

describe("uploadSharpest", () => {
  const blobOf = (scale: number) => new Blob([`x${scale}`]);
  const scaleOf = async (b: Blob) => Number((await b.text()).slice(1));

  it("uploads the sharp export when the upload takes it", async () => {
    const rendered: number[] = [];
    const out = await uploadSharpest(
      3,
      async (k) => { rendered.push(k); return blobOf(k); },
      async (b) => `id-${await scaleOf(b)}`,
      null,
    );
    expect(out).toEqual({ result: "id-3", scale: 3, format: "png" });
    expect(rendered).toEqual([3]);
  });

  it("falls back to 1× once when the sharp upload is refused", async () => {
    const tried: number[] = [];
    const out = await uploadSharpest(
      4,
      async (k) => blobOf(k),
      async (b) => {
        const k = await scaleOf(b);
        tried.push(k);
        if (k > 1) throw new ApiError("too large", "too_large", 413);
        return `id-${k}`;
      },
      null,
    );
    expect(out).toEqual({ result: "id-1", scale: 1, format: "png" });
    expect(tried).toEqual([4, 1]);
  });

  it("falls back on a bare 413 (the body-size guard has no slug)", async () => {
    const tried: number[] = [];
    const out = await uploadSharpest(
      2,
      async (k) => blobOf(k),
      async (b) => {
        const k = await scaleOf(b);
        tried.push(k);
        if (k > 1) throw new ApiError("413", undefined, 413);
        return `id-${k}`;
      },
      null,
    );
    expect(out).toEqual({ result: "id-1", scale: 1, format: "png" });
    expect(tried).toEqual([2, 1]);
  });

  it("does not fall back on an error that is not about size", async () => {
    for (const err of [new Error("offline"), new ApiError("archived", "hunt_archived", 403),
                       new ApiError("Not a supported image", "Not a supported image", 400)]) {
      const tried: number[] = [];
      await expect(uploadSharpest(
        3,
        async (k) => blobOf(k),
        async (b) => { tried.push(await scaleOf(b)); throw err; },
        null,
      )).rejects.toBe(err);
      expect(tried).toEqual([3]);
    }
  });

  it("does not retry a 1× export, and reports the failure", async () => {
    let tries = 0;
    await expect(uploadSharpest(
      1,
      async (k) => blobOf(k),
      async () => { tries++; throw new Error("offline"); },
      null,
    )).rejects.toThrow("offline");
    expect(tries).toBe(1);
  });

  it("reports the 1× failure when both are refused", async () => {
    await expect(uploadSharpest(
      2,
      async (k) => blobOf(k),
      async (b) => { throw new ApiError(`refused at ${await scaleOf(b)}`, "too_large", 413); },
      null,
    )).rejects.toThrow("refused at 1");
  });

  describe("with a known upload cap", () => {
    const MB = 1024 * 1024;
    const CAP = 25 * MB;
    // sizeOf(scale, format) -> bytes; records each render.
    const harness = (sizeOf: (k: number, f: ExportFormat) => number) => {
      const rendered: string[] = [];
      const uploaded: { size: number; format: ExportFormat }[] = [];
      return {
        rendered,
        uploaded,
        render: async (k: number, f: ExportFormat) => {
          rendered.push(`${f}@${k}`);
          return new Blob([new Uint8Array(sizeOf(k, f))]);
        },
        upload: async (b: Blob, f: ExportFormat) => { uploaded.push({ size: b.size, format: f }); return "id"; },
      };
    };

    it("uploads the PNG when it fits", async () => {
      const h = harness(() => 10 * MB);
      const out = await uploadSharpest(2, h.render, h.upload, CAP);
      expect(out).toEqual({ result: "id", scale: 2, format: "png" });
      expect(h.rendered).toEqual(["png@2"]);
      expect(h.uploaded).toEqual([{ size: 10 * MB, format: "png" }]);
    });

    it("uploads a full-scale JPEG when only the PNG is over the cap", async () => {
      const h = harness((_k, f) => (f === "png" ? 64 * MB : 8 * MB));
      const out = await uploadSharpest(2, h.render, h.upload, CAP);
      expect(out).toEqual({ result: "id", scale: 2, format: "jpeg" });
      expect(h.rendered).toEqual(["png@2", "jpeg@2"]);
      expect(h.uploaded).toEqual([{ size: 8 * MB, format: "jpeg" }]);
    });

    it("steps the JPEG scale down, between 1 and full, when full scale is still over", async () => {
      // JPEG size grows with scale squared: 40 MB at 3 -> 4.4 MB per unit scale^2.
      const h = harness((k, f) => (f === "png" ? 90 * MB : Math.round(40 * MB * (k / 3) ** 2)));
      const out = await uploadSharpest(3, h.render, h.upload, CAP);
      expect(out.format).toBe("jpeg");
      expect(out.scale).toBeLessThan(3);
      expect(out.scale).toBeGreaterThan(1);
      expect(h.uploaded).toHaveLength(1);
      expect(h.uploaded[0].size).toBeLessThanOrEqual(CAP);
    });

    it("never uploads and gives up when every attempt is over the cap", async () => {
      const h = harness(() => 64 * MB);
      const upload = vi.fn(h.upload);
      await expect(uploadSharpest(4, h.render, upload, CAP))
        .rejects.toThrow("Too large to save (64 MB; the limit is 25 MB)");
      expect(upload).not.toHaveBeenCalled();
      expect(h.rendered.length).toBeLessThanOrEqual(5);
      expect(h.rendered[h.rendered.length - 1]).toBe("jpeg@1");
    });

    it("at scale 1 tries PNG then JPEG only, with no step-down", async () => {
      const over = harness(() => 64 * MB);
      const upload = vi.fn(over.upload);
      await expect(uploadSharpest(1, over.render, upload, CAP))
        .rejects.toThrow("Too large to save (64 MB; the limit is 25 MB)");
      expect(over.rendered).toEqual(["png@1", "jpeg@1"]);
      expect(upload).not.toHaveBeenCalled();

      const fits = harness((_k, f) => (f === "png" ? 30 * MB : 6 * MB));
      const out = await uploadSharpest(1, fits.render, fits.upload, CAP);
      expect(out).toEqual({ result: "id", scale: 1, format: "jpeg" });
      expect(fits.rendered).toEqual(["png@1", "jpeg@1"]);
    });
  });
});

describe("renderExport jpeg", () => {
  afterEach(() => { vi.unstubAllGlobals(); });

  const run = async (format?: "png" | "jpeg") => {
    const calls: unknown[][] = [];
    const rec = (op: string) => (...a: unknown[]) => { calls.push([op, ...a]); };
    const ctx = new Proxy({} as Record<string, unknown>, {
      get: (t, k: string) => (k in t ? t[k] : rec(k)),
      set: (t, k: string, v) => { t[k] = v; calls.push(["set " + k, v]); return true; },
    });
    const toBlob = vi.fn((cb: (b: Blob | null) => void) => cb(new Blob(["x"])));
    const canvas = { width: 0, height: 0, getContext: () => ctx, toBlob };
    vi.stubGlobal("document", { createElement: () => canvas });
    const scene: Scene = { background: null, layers: [] };
    await renderExport(scene, new Map(), { x: 0, y: 0, w: 10, h: 5 }, 2, format);
    return { calls, toBlob };
  };

  it("fills the empty areas white and encodes image/jpeg at JPEG_QUALITY", async () => {
    const { calls, toBlob } = await run("jpeg");
    expect(JPEG_QUALITY).toBe(0.92);
    const fillAt = calls.findIndex((c) => c[0] === "fillRect");
    expect(calls[fillAt]).toEqual(["fillRect", 0, 0, 20, 10]);
    const before = calls.slice(0, fillAt);
    expect(before).toContainEqual(["set fillStyle", "#ffffff"]);
    expect(before).toContainEqual(["set globalCompositeOperation", "destination-over"]);
    expect(toBlob.mock.calls[0].slice(1)).toEqual(["image/jpeg", 0.92]);
  });

  it("leaves a PNG export unfilled", async () => {
    const { calls, toBlob } = await run();
    expect(calls.some((c) => c[0] === "fillRect")).toBe(false);
    expect(toBlob.mock.calls[0].slice(1)).toEqual(["image/png", undefined]);
  });
});
