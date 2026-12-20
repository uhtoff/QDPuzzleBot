// Alpha samples of jigsaw piece images, so a click on a see-through part of a
// piece falls through to whatever is beneath it. A sample is a small (<= 256 px
// wide) copy of the image's alpha channel; a piece with no sample yet (still
// loading, failed, no canvas support) is treated as solid, as it always was.
import type { MediaMark } from "../types";

export type Sample = { w: number; h: number; alpha: Uint8ClampedArray };

/** A pixel counts as part of the piece when its alpha is above this. */
export const SOLID_ALPHA = 16;
const SAMPLE_WIDTH = 256;

/** Alpha (0..255) at u, v in 0..1 of the image's own box (nearest pixel). */
export function alphaAt(s: Sample, u: number, v: number): number {
  const x = Math.min(s.w - 1, Math.max(0, Math.floor(u * s.w)));
  const y = Math.min(s.h - 1, Math.max(0, Math.floor(v * s.h)));
  return s.alpha[y * s.w + x];
}

export const isSolidAt = (s: Sample, u: number, v: number): boolean => alphaAt(s, u, v) > SOLID_ALPHA;

const samples = new Map<number, Sample | "pending">();

/** The cached state of a media id: undefined if never requested. */
export const alphaState = (mediaId: number) => samples.get(mediaId);

const loading = new Map<number, Promise<void>>();

/** Start decoding a media image's alpha, once. The promise settles (never rejects)
 *  when the sample is stored or the attempt has failed. */
export function requestAlphaSample(mediaId: number, url = `/api/media/${mediaId}`): Promise<void> {
  const started = loading.get(mediaId);
  if (started) return started;
  samples.set(mediaId, "pending");
  const p = (async () => {
    let full: ImageBitmap | undefined, bmp: ImageBitmap | undefined;
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(String(res.status));
      const blob = await res.blob();
      full = await createImageBitmap(blob);
      const w = Math.min(SAMPLE_WIDTH, full.width);
      const h = Math.max(1, Math.round((full.height * w) / full.width));
      bmp = await createImageBitmap(full, { resizeWidth: w, resizeHeight: h });
      const ctx = typeof OffscreenCanvas !== "undefined"
        ? new OffscreenCanvas(w, h).getContext("2d")
        : Object.assign(document.createElement("canvas"), { width: w, height: h }).getContext("2d");
      if (!ctx) throw new Error("no canvas");
      (ctx as CanvasRenderingContext2D).drawImage(bmp, 0, 0);
      const data = (ctx as CanvasRenderingContext2D).getImageData(0, 0, w, h).data;
      const alpha = new Uint8ClampedArray(w * h);
      for (let i = 0; i < alpha.length; i++) alpha[i] = data[i * 4 + 3];
      samples.set(mediaId, { w, h, alpha });
    } catch {
      // Not cached: the next request (a render, a press) tries again, once per call.
      samples.delete(mediaId);
      loading.delete(mediaId);
    } finally {
      full?.close();
      bmp?.close();
    }
  })();
  if (samples.get(mediaId) === "pending") loading.set(mediaId, p);
  return p;
}

/** Whether the piece is solid at u, v of its own box. Starts the sample if it
 *  was never asked for; a missing sample answers "solid". */
export function pieceIsSolid(m: MediaMark, u: number, v: number): boolean {
  const media = m.shape.media;
  if (media == null) return true;
  const s = samples.get(media);
  if (s === undefined) { void requestAlphaSample(media); return true; }
  if (s === "pending") return true;
  return isSolidAt(s, u, v);
}

/** Test seam: put a state straight into the cache (undefined clears it). */
export function setAlphaStateForTest(mediaId: number, state: Sample | "pending" | undefined): void {
  if (state === undefined) { samples.delete(mediaId); loading.delete(mediaId); } else samples.set(mediaId, state);
}
