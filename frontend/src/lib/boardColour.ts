// Whether a picture is one flat colour (a jigsaw board), and which. A grown board is drawn in
// that colour beyond the picture's edge; a photo has no such colour, so its extra room stays
// the margin's grey on screen and clear in exports.

/** The one colour of these RGBA pixels as "#rrggbb", or null when they differ by more than
 *  `tolerance` per channel or any is see-through. */
export function plainColour(data: ArrayLike<number>, tolerance = 2): string | null {
  if (data.length < 4) return null;
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] !== 255) return null;
    for (let c = 0; c < 3; c++) if (Math.abs(data[i + c] - data[c]) > tolerance) return null;
  }
  return `#${[0, 1, 2].map((c) => data[c].toString(16).padStart(2, "0")).join("")}`;
}

const SAMPLE = 16;

/** The flat colour of a loaded, same-origin picture, or null: it is drawn small and every pixel
 *  compared, so a board of any size costs the same. Null too where there is no canvas. */
export function samplePlainColour(source: CanvasImageSource): string | null {
  try {
    const canvas = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(SAMPLE, SAMPLE)
      : Object.assign(document.createElement("canvas"), { width: SAMPLE, height: SAMPLE });
    const ctx = canvas.getContext("2d", { willReadFrequently: true }) as CanvasRenderingContext2D | null;
    if (!ctx) return null;
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(source, 0, 0, SAMPLE, SAMPLE);
    return plainColour(ctx.getImageData(0, 0, SAMPLE, SAMPLE).data);
  } catch {
    return null;
  }
}
