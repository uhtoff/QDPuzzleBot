// Ctrl+wheel zoom keeps the picture point under the pointer where it was, in the mark-up
// editor and the overlay editor, at display scaling 1 and 1.5. A user on Windows reported
// the zoom centring "somewhere off to the right" (2026-12-20).
import zlib from "node:zlib";
import type { Locator, Page } from "@playwright/test";
import { expect, openBoard, openDrawer, test } from "./helpers";

// White, 400x300, with one red 4x4 square at (300,100)-(304,104): the overlay editor draws
// to canvases, so the square is how the test finds a picture point on screen there. A PNG,
// not an SVG: the overlay decodes with createImageBitmap, which refuses SVG.
function png(w: number, h: number, red: { x: number; y: number; s: number }): Buffer {
  const raw = Buffer.alloc((w * 3 + 1) * h, 0xff);
  for (let y = 0; y < h; y++) {
    raw[y * (w * 3 + 1)] = 0; // filter: none
    for (let x = red.x; x < red.x + red.s && y >= red.y && y < red.y + red.s; x++) {
      const i = y * (w * 3 + 1) + 1 + x * 3;
      raw[i + 1] = 0;
      raw[i + 2] = 0;
    }
  }
  const chunk = (type: string, data: Buffer) => {
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(zlib.crc32(td));
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0);
  ihdr.writeUInt32BE(h, 4);
  ihdr.set([8, 2, 0, 0, 0], 8); // 8-bit RGB
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0)),
  ]);
}
const PNG = png(400, 300, { x: 300, y: 100, s: 4 });
const MEDIA_ID = 9101;
const PUZZLE = "Duck Pond";

async function withImage(page: Page) {
  await page.route(/\/api\/puzzles\/\d+\/images$/, (r) => r.fulfill({
    json: [{ id: 1, media_id: MEDIA_ID, media_url: `/api/media/${MEDIA_ID}`, source_region_id: null, position: 0, caption: null }],
  }));
  await page.route(new RegExp(`/api/media/${MEDIA_ID}(/.*)?$`), (r) => {
    const p = new URL(r.request().url()).pathname;
    if (p.endsWith("/markup")) return r.fulfill({ json: [] });
    if (p.endsWith("/info")) return r.fulfill({ json: { id: MEDIA_ID, caption: null } });
    return r.fulfill({ contentType: "image/png", body: PNG });
  });
  await openBoard(page);
  await openDrawer(page, PUZZLE);
}

async function ctrlWheel(page: Page, x: number, y: number, deltaY: number) {
  await page.mouse.move(x, y);
  await page.keyboard.down("Control");
  await page.mouse.wheel(0, deltaY);
  await page.keyboard.up("Control");
}

/** Until the element stops moving: the modal's opening transition slides it, and a box
 *  read mid-slide would be measured against a different layout from the zoom's. */
async function still(el: Locator) {
  await expect.poll(() => el.evaluate((e) => new Promise<boolean>((done) => {
    const a = e.getBoundingClientRect();
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const b = e.getBoundingClientRect();
      done(a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height);
    }));
  }))).toBe(true);
}

for (const dpr of [1, 1.5]) {
  test.describe(`wheel zoom at devicePixelRatio ${dpr}`, () => {
    test.use({ deviceScaleFactor: dpr });

    test("mark-up editor: the point under the pointer stays under it", async ({ page }) => {
      await withImage(page);
      await page.getByTitle("Mark up").first().click();
      const img = page.getByRole("dialog").locator(`img[draggable=false][src="/api/media/${MEDIA_ID}"]`);
      await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
      await still(img);
      const before = (await img.boundingBox())!;
      // Right of centre, where an offset anchor shows most.
      const px = before.x + before.width * 0.8;
      const py = before.y + before.height * 0.3;
      const norm = (b: typeof before) => ({ x: (px - b.x) / b.width, y: (py - b.y) / b.height });
      const n0 = norm(before);
      await ctrlWheel(page, px, py, -300);
      await expect.poll(async () => (await img.boundingBox())!.width).toBeGreaterThan(before.width * 1.2);
      await still(img);
      const after = (await img.boundingBox())!;
      const n1 = norm(after);
      // Within half a screen pixel of where it was.
      expect(Math.abs(n1.x - n0.x) * after.width).toBeLessThan(0.5);
      expect(Math.abs(n1.y - n0.y) * after.height).toBeLessThan(0.5);
    });

    test("overlay editor: the point under the pointer stays under it", async ({ page }) => {
      await withImage(page);
      await page.getByRole("button", { name: "Overlay", exact: true }).click();
      await page.getByRole("button", { name: "Start", exact: true }).click();
      const area = page.locator("[data-overlay-canvas]");
      /** The red square's centre on screen, in CSS px, from the canvases' pixels. */
      const red = () => area.evaluate((el) => {
        const r = el.getBoundingClientRect();
        for (const c of Array.from(el.querySelectorAll("canvas"))) {
          const d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
          let n = 0, sx = 0, sy = 0;
          for (let i = 0; i < d.length; i += 4) {
            if (d[i] > 200 && d[i + 1] < 60 && d[i + 2] < 60 && d[i + 3] > 200) {
              const p = i / 4;
              n++; sx += p % c.width; sy += Math.floor(p / c.width);
            }
          }
          if (n > 0) {
            const k = c.width / r.width;
            return { x: r.left + (sx / n + 0.5) / k, y: r.top + (sy / n + 0.5) / k, n };
          }
        }
        return null;
      });
      await expect.poll(red).not.toBeNull();
      const r0 = (await red())!;
      await ctrlWheel(page, r0.x, r0.y, -300);
      await expect.poll(async () => (await red())?.n ?? 0).toBeGreaterThan(r0.n * 1.5);
      const r1 = (await red())!;
      expect(Math.abs(r1.x - r0.x)).toBeLessThan(1);
      expect(Math.abs(r1.y - r0.y)).toBeLessThan(1);
    });
  });
}
