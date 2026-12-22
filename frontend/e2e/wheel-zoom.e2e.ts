// Ctrl+wheel zoom keeps the picture point under the pointer where it was, in the mark-up
// editor and the overlay editor, at display scaling 1 and 1.5. A user on Windows reported
// the zoom centring "somewhere off to the right" (2026-12-20).
import type { Page } from "@playwright/test";
import { MEDIA_ID, expect, still, test, withImage } from "./helpers";

async function ctrlWheel(page: Page, x: number, y: number, deltaY: number) {
  await page.mouse.move(x, y);
  await page.keyboard.down("Control");
  await page.mouse.wheel(0, deltaY);
  await page.keyboard.up("Control");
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
      await still(area);
      const r0 = (await red())!;
      await ctrlWheel(page, r0.x, r0.y, -300);
      await expect.poll(async () => (await red())?.n ?? 0).toBeGreaterThan(r0.n * 1.5);
      const r1 = (await red())!;
      expect(Math.abs(r1.x - r0.x)).toBeLessThan(1);
      expect(Math.abs(r1.y - r0.y)).toBeLessThan(1);
    });
  });
}
