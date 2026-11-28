import { describe, expect, it } from "vitest";
import {
  BLEND_OP,
  CROP_DIM_ALPHA,
  drawChrome,
  drawScene,
  drawUnderlay,
  exportView,
  type DrawCtx,
} from "./draw";
import { cropHandlePoints } from "./crop";
import { exportBounds } from "./geometry";
import type { Background, Layer, Scene } from "./types";

type Rec = { op: string; args: unknown[] };

/** Records method calls and property sets, in order. */
function fakeCtx(): { ctx: DrawCtx; log: Rec[] } {
  const log: Rec[] = [];
  const props: Record<string, unknown> = {};
  const ctx = new Proxy(props, {
    get(t, k: string) {
      if (k in t) return t[k];
      return (...args: unknown[]) => {
        log.push({ op: k, args });
      };
    },
    set(t, k: string, v) {
      t[k] = v;
      log.push({ op: `set:${k}`, args: [v] });
      return true;
    },
  }) as unknown as DrawCtx;
  return { ctx, log };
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
const layer = (id: string, o: Partial<Layer> = {}): Layer => ({
  id,
  label: id,
  srcW: 80,
  srcH: 40,
  cx: 50,
  cy: 50,
  sx: 1,
  sy: 1,
  rot: 0,
  opacity: 1,
  blend: "normal",
  crop: { x: 0, y: 0, w: 80, h: 40 },
  flipX: false,
  visible: true,
  ...o,
});
const img = (name: string) => ({ name }) as unknown as CanvasImageSource;
const images = new Map<string, CanvasImageSource>([
  ["bg", img("bg")],
  ["a", img("a")],
  ["b", img("b")],
]);
const view = { scale: 2, offset: { x: 30, y: 10 } };
const size = { w: 600, h: 400 };
const lastOf = (log: Rec[], op: string) => log.filter((r) => r.op === op).pop();
const draws = (log: Rec[]) => log.filter((r) => r.op === "drawImage");

describe("drawScene", () => {
  it("skips a hidden layer", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      { background: bg, layers: [layer("a", { visible: false })] },
      images,
      view,
      size,
    );
    expect(draws(log).some((r) => r.args[0] === images.get("a"))).toBe(false);
    expect(draws(log)).toHaveLength(1);
  });

  it("skips a layer or background whose image is missing", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      { background: bg, layers: [layer("zzz"), layer("a")] },
      images,
      view,
      size,
    );
    expect(draws(log).map((r) => r.args[0])).toEqual([
      images.get("bg"),
      images.get("a"),
    ]);
    const f = fakeCtx();
    drawScene(f.ctx, { background: bg, layers: [] }, new Map(), view, size);
    expect(draws(f.log)).toHaveLength(0);
  });

  it("draws background, then layers bottom to top", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      { background: bg, layers: [layer("a"), layer("b")] },
      images,
      view,
      size,
    );
    expect(draws(log).map((r) => r.args[0])).toEqual([
      images.get("bg"),
      images.get("a"),
      images.get("b"),
    ]);
  });

  it("sets blend op and alpha before drawImage, and resets for the next layer", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      {
        background: null,
        layers: [layer("a", { blend: "difference", opacity: 0.4 }), layer("b")],
      },
      images,
      view,
      size,
    );
    const iA = log.findIndex(
      (r) => r.op === "drawImage" && r.args[0] === images.get("a"),
    );
    const iB = log.findIndex(
      (r) => r.op === "drawImage" && r.args[0] === images.get("b"),
    );
    const last = (before: number, op: string) =>
      lastOf(log.slice(0, before), op)?.args[0];
    expect(last(iA, "set:globalCompositeOperation")).toBe("difference");
    expect(last(iA, "set:globalAlpha")).toBe(0.4);
    expect(last(iB, "set:globalCompositeOperation")).toBe("source-over");
    expect(last(iB, "set:globalAlpha")).toBe(1);
  });

  it("maps every blend to its composite op", () => {
    expect(BLEND_OP).toEqual({
      normal: "source-over",
      multiply: "multiply",
      screen: "screen",
      difference: "difference",
    });
  });

  it("draws the crop rect centred on the origin", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      {
        background: null,
        layers: [layer("a", { crop: { x: 10, y: 5, w: 60, h: 30 } })],
      },
      images,
      view,
      size,
    );
    expect(draws(log)[0].args).toEqual([
      images.get("a"),
      10,
      5,
      60,
      30,
      -30,
      -15,
      60,
      30,
    ]);
  });

  it("applies view then centre, rotation and flipped scale per layer", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      {
        background: null,
        layers: [
          layer("a", { cx: 7, cy: 9, rot: 90, sx: 2, sy: 3, flipX: true }),
        ],
      },
      images,
      view,
      size,
    );
    const i = log.findIndex((r) => r.op === "drawImage");
    const seq = log
      .slice(0, i)
      .filter((r) =>
        ["setTransform", "translate", "rotate", "scale"].includes(r.op),
      )
      .slice(-4);
    expect(seq[0]).toEqual({ op: "setTransform", args: [2, 0, 0, 2, 30, 10] });
    expect(seq[1]).toEqual({ op: "translate", args: [7, 9] });
    expect(seq[2].op).toBe("rotate");
    expect(seq[2].args[0]).toBeCloseTo(Math.PI / 2);
    expect(seq[3]).toEqual({ op: "scale", args: [-2, 3] });
  });

  it("draws the background from its crop to (0,0,w,h), mirrored when flipped", () => {
    const { ctx, log } = fakeCtx();
    const b = {
      ...bg,
      crop: { x: 4, y: 6, w: 100, h: 50 },
      flipX: true,
      opacity: 0.5,
    };
    drawScene(ctx, { background: b, layers: [] }, images, view, size);
    expect(draws(log)[0].args).toEqual([
      images.get("bg"),
      4,
      6,
      100,
      50,
      0,
      0,
      200,
      100,
    ]);
    const i = log.findIndex((r) => r.op === "drawImage");
    const before = log.slice(0, i);
    expect(lastOf(before, "scale")?.args).toEqual([-1, 1]);
    expect(lastOf(before, "set:globalAlpha")?.args[0]).toBe(0.5);
    expect(lastOf(before, "set:globalCompositeOperation")?.args[0]).toBe(
      "source-over",
    );
  });

  it("restores state after each drawn item", () => {
    const { ctx, log } = fakeCtx();
    drawScene(
      ctx,
      { background: bg, layers: [layer("a")] },
      images,
      view,
      size,
    );
    const count = (op: string) => log.filter((r) => r.op === op).length;
    expect(count("save")).toBe(count("restore"));
    expect(count("save")).toBeGreaterThanOrEqual(2);
  });

  it("clears the whole canvas", () => {
    const { ctx, log } = fakeCtx();
    drawScene(ctx, { background: bg, layers: [] }, images, view, size);
    expect(log.find((r) => r.op === "clearRect")?.args).toEqual([
      0, 0, 600, 400,
    ]);
  });

  it("screen and export draws match except setTransform arguments", () => {
    const scene: Scene = {
      background: bg,
      layers: [
        layer("a", { rot: 30, blend: "multiply", opacity: 0.6, flipX: true }),
        layer("b", { cx: 220, cy: -20, sx: 1.5, blend: "difference" }),
      ],
    };
    const bounds = exportBounds(scene);
    const strip = (log: Rec[]) =>
      log.map((r) => (r.op === "setTransform" ? { op: r.op, args: [] } : r));
    const s = fakeCtx();
    drawScene(s.ctx, scene, images, view, size);
    const e = fakeCtx();
    drawScene(e.ctx, scene, images, exportView(bounds), size);
    expect(strip(e.log)).toEqual(strip(s.log));
    expect(s.log.length).toBeGreaterThan(20);
    // Scaled for sharpness: still the same calls.
    const k = fakeCtx();
    drawScene(k.ctx, scene, images, exportView(bounds, 2), size);
    expect(strip(k.log)).toEqual(strip(s.log));
    // ...and the setTransform args do differ, so the strip is doing work.
    expect(e.log.filter((r) => r.op === "setTransform")[1].args).not.toEqual(
      s.log.filter((r) => r.op === "setTransform")[1].args,
    );
  });
});

describe("exportView", () => {
  it("is a unit scale that moves the bounds origin to 0,0", () => {
    expect(exportView({ x: -12, y: 7, w: 50, h: 50 })).toEqual({
      scale: 1,
      offset: { x: 12, y: -7 },
    });
  });

  it("at scale k, maps the bounds origin to 0,0 and one bg px to k output px", () => {
    const b = { x: -12, y: 7, w: 50, h: 50 };
    const v = exportView(b, 2);
    expect(v.scale).toBe(2);
    const out = (p: { x: number; y: number }) => ({ x: p.x * v.scale + v.offset.x, y: p.y * v.scale + v.offset.y });
    expect(out({ x: b.x, y: b.y })).toEqual({ x: 0, y: 0 });
    expect(out({ x: b.x + 1, y: b.y + 3 })).toEqual({ x: 2, y: 6 });
  });
});

describe("drawUnderlay / drawChrome", () => {
  it("underlay runs against the fake", () => {
    const { ctx, log } = fakeCtx();
    drawUnderlay(ctx, bg, view, size, "#ccc");
    expect(log.length).toBeGreaterThan(0);
  });

  it("chrome runs, with and without a selection and in crop mode", () => {
    const scene: Scene = { background: bg, layers: [layer("a", { rot: 20 })] };
    for (const [sel, cropMode] of [
      [null, false],
      ["a", false],
      ["a", true],
    ] as const) {
      const { ctx, log } = fakeCtx();
      drawChrome(ctx, scene, sel, view, size, { cropMode });
      expect(log.some((r) => r.op === "strokeRect" || r.op === "stroke")).toBe(
        true,
      );
    }
  });
});

describe("drawChrome in crop mode", () => {
  const img = { tag: "img" } as unknown as CanvasImageSource;
  const sel = layer("a", { rot: 30, sx: 2, sy: 3, cx: 60, cy: 70, crop: { x: 10, y: 5, w: 40, h: 20 } });
  const scene: Scene = { background: bg, layers: [sel] };
  const draft = { x: 4, y: 6, w: 30, h: 12 };

  it("draws the whole image dimmed, then the draft rect bright, unrotated in source px", () => {
    const { ctx, log } = fakeCtx();
    drawChrome(ctx, scene, "a", view, size, { cropMode: true, cropDraft: draft, cropImage: img });
    const ops = log.filter((r) =>
      ["rotate", "drawImage", "set:globalAlpha", "translate", "scale"].includes(r.op),
    );
    expect(ops.some((r) => r.op === "rotate")).toBe(false);
    expect(ops).toEqual([
      { op: "translate", args: [60, 70] },
      { op: "scale", args: [2, 3] },
      { op: "translate", args: [-30, -15] }, // applied crop's centre
      { op: "set:globalAlpha", args: [CROP_DIM_ALPHA] },
      { op: "drawImage", args: [img, 0, 0, 80, 40, 0, 0, 80, 40] },
      { op: "set:globalAlpha", args: [1] },
      { op: "drawImage", args: [img, 4, 6, 30, 12, 4, 6, 30, 12] },
    ]);
  });

  it("mirrors a flipped layer", () => {
    const { ctx, log } = fakeCtx();
    drawChrome(ctx, { background: bg, layers: [{ ...sel, flipX: true }] }, "a", view, size,
      { cropMode: true, cropDraft: draft, cropImage: img });
    expect(log.find((r) => r.op === "scale")?.args).toEqual([-2, 3]);
  });

  it("draws the eight edge handles of the draft, not the transform handles", () => {
    const { ctx, log } = fakeCtx();
    drawChrome(ctx, scene, "a", view, size, { cropMode: true, cropDraft: draft, cropImage: img });
    const rects = log.filter((r) => r.op === "fillRect").map((r) => r.args.slice(0, 2));
    const hp = cropHandlePoints(sel, draft, view);
    expect(rects).toHaveLength(8);
    for (const p of Object.values(hp)) {
      expect(rects).toContainEqual([p.x - 4, p.y - 4]);
    }
    expect(log.some((r) => r.op === "arc")).toBe(false);
  });

  it("without an image still draws the rect and handles", () => {
    const { ctx, log } = fakeCtx();
    drawChrome(ctx, scene, "a", view, size, { cropMode: true, cropDraft: draft });
    expect(log.some((r) => r.op === "drawImage")).toBe(false);
    expect(log.filter((r) => r.op === "fillRect")).toHaveLength(8);
  });
});
