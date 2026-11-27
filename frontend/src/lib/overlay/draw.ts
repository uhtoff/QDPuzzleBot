/** Canvas drawing for the image-overlay tool. The scene draw is shared by the
 *  screen canvas and the export canvas: only the ViewTransform differs. */
import type { ViewTransform } from "../canvasMath";
import {
  FRAME,
  HANDLE_PX,
  handlePoints,
  exportBounds,
  layerCorners,
} from "./geometry";
import type { Background, Blend, Bounds, Scene } from "./types";

export type DrawCtx = Pick<
  CanvasRenderingContext2D,
  | "save"
  | "restore"
  | "setTransform"
  | "translate"
  | "rotate"
  | "scale"
  | "drawImage"
  | "clearRect"
  | "fillRect"
  | "strokeRect"
  | "beginPath"
  | "moveTo"
  | "lineTo"
  | "closePath"
  | "stroke"
  | "fill"
  | "arc"
  | "setLineDash"
> & {
  globalAlpha: number;
  globalCompositeOperation: GlobalCompositeOperation;
  fillStyle: string | CanvasGradient | CanvasPattern;
  strokeStyle: string | CanvasGradient | CanvasPattern;
  lineWidth: number;
};

type Size = { w: number; h: number };

export const BLEND_OP: Record<Blend, GlobalCompositeOperation> = {
  normal: "source-over",
  multiply: "multiply",
  screen: "screen",
  difference: "difference",
};

const setView = (ctx: DrawCtx, v: ViewTransform) =>
  ctx.setTransform(v.scale, 0, 0, v.scale, v.offset.x, v.offset.y);

/** `size` is in canvas (device) pixels; `view` maps background px to them. */
export function drawScene(
  ctx: DrawCtx,
  scene: Scene,
  images: Map<string, CanvasImageSource>,
  view: ViewTransform,
  size: Size,
): void {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, size.w, size.h);

  const bg = scene.background;
  const bgImg = bg ? images.get(bg.id) : undefined;
  if (bg && bg.visible && bgImg) {
    ctx.save();
    setView(ctx, view);
    ctx.globalAlpha = bg.opacity;
    ctx.globalCompositeOperation = "source-over";
    if (bg.flipX) {
      ctx.translate(bg.w, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(
      bgImg,
      bg.crop.x,
      bg.crop.y,
      bg.crop.w,
      bg.crop.h,
      0,
      0,
      bg.w,
      bg.h,
    );
    ctx.restore();
  }

  for (const l of scene.layers) {
    const img = images.get(l.id);
    if (!l.visible || !img) continue;
    ctx.save();
    setView(ctx, view);
    ctx.translate(l.cx, l.cy);
    ctx.rotate((l.rot * Math.PI) / 180);
    ctx.scale(l.sx * (l.flipX ? -1 : 1), l.sy);
    ctx.globalAlpha = l.opacity;
    ctx.globalCompositeOperation = BLEND_OP[l.blend];
    ctx.drawImage(
      img,
      l.crop.x,
      l.crop.y,
      l.crop.w,
      l.crop.h,
      -l.crop.w / 2,
      -l.crop.h / 2,
      l.crop.w,
      l.crop.h,
    );
    ctx.restore();
  }
}

/** Frame shading over the FRAME area, checkerboard over the background rect.
 *  Drawn on a separate canvas under the scene, never into it. */
export function drawUnderlay(
  ctx: DrawCtx,
  bg: Background,
  view: ViewTransform,
  size: Size,
  checker: CanvasPattern | string,
): void {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, size.w, size.h);
  const fx = bg.w * FRAME;
  const fy = bg.h * FRAME;
  ctx.save();
  setView(ctx, view);
  ctx.fillStyle = "rgba(128, 128, 128, 0.18)";
  ctx.fillRect(-fx, -fy, bg.w + 2 * fx, bg.h + 2 * fy);
  ctx.fillStyle = checker;
  ctx.fillRect(0, 0, bg.w, bg.h);
  ctx.restore();
}

const ACCENT = "#228be6";

function strokeBounds(ctx: DrawCtx, b: Bounds, view: ViewTransform) {
  ctx.strokeRect(
    b.x * view.scale + view.offset.x,
    b.y * view.scale + view.offset.y,
    b.w * view.scale,
    b.h * view.scale,
  );
}

/** Screen-space overlay: export-bounds outline, selected layer box + handles. */
export function drawChrome(
  ctx: DrawCtx,
  scene: Scene,
  selectedId: string | null,
  view: ViewTransform,
  size: Size,
  opts: { cropMode: boolean },
): void {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, size.w, size.h);
  ctx.save();
  ctx.lineWidth = 1;
  ctx.strokeStyle = "rgba(0, 0, 0, 0.6)";
  ctx.setLineDash([6, 4]);
  strokeBounds(ctx, exportBounds(scene), view);
  ctx.setLineDash([]);

  const sel = scene.layers.find((l) => l.id === selectedId);
  if (sel) {
    const corners = layerCorners(sel).map((p) => ({
      x: p.x * view.scale + view.offset.x,
      y: p.y * view.scale + view.offset.y,
    }));
    ctx.strokeStyle = ACCENT;
    ctx.lineWidth = opts.cropMode ? 2 : 1;
    ctx.beginPath();
    ctx.moveTo(corners[0].x, corners[0].y);
    for (const c of corners.slice(1)) ctx.lineTo(c.x, c.y);
    ctx.closePath();
    ctx.stroke();

    if (!opts.cropMode) {
      const hp = handlePoints(sel, view);
      // Stem from the top-edge midpoint out to the rotate handle.
      ctx.beginPath();
      ctx.moveTo(hp.n.x, hp.n.y);
      ctx.lineTo(hp.rotate.x, hp.rotate.y);
      ctx.stroke();
      ctx.fillStyle = "#ffffff";
      for (const [name, p] of Object.entries(hp)) {
        if (name === "rotate") {
          ctx.beginPath();
          ctx.arc(p.x, p.y, HANDLE_PX / 2, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          ctx.fillRect(
            p.x - HANDLE_PX / 2,
            p.y - HANDLE_PX / 2,
            HANDLE_PX,
            HANDLE_PX,
          );
          ctx.strokeRect(
            p.x - HANDLE_PX / 2,
            p.y - HANDLE_PX / 2,
            HANDLE_PX,
            HANDLE_PX,
          );
        }
      }
    }
  }
  ctx.restore();
}

/** Export canvas view: 1 output px = 1 background px, bounds origin at 0,0. */
export function exportView(bounds: Bounds): ViewTransform {
  return { scale: 1, offset: { x: -bounds.x, y: -bounds.y } };
}
