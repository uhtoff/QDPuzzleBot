// One way to pan and zoom, in the mark-up editor and the overlay editor: the plain wheel pans;
// Space+drag, middle-drag and Ctrl+drag pan; zoom-out stops at half of Fit; and typing a space
// into a text mark does not pan. The red square in the test picture is the marker.
import type { Page } from "@playwright/test";
import { MEDIA_ID, expect, still, test, withImage } from "./helpers";

type Pt = { x: number; y: number };
type Editor = {
  /** The red square's centre on screen, CSS px. */
  square: () => Promise<Pt>;
  /** Where zoom-out is measured from: the point the square's distance scales about. */
  centre: () => Promise<Pt>;
};

async function openMarkup(page: Page): Promise<Editor> {
  await withImage(page);
  await page.getByTitle("Mark up").first().click();
  const img = page.getByRole("dialog").locator(`img[draggable=false][src="/api/media/${MEDIA_ID}"]`);
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
  await still(img);
  // A drawing tool, so that a drag which fails to pan would draw (and hit the unmocked API).
  await page.getByRole("button", { name: "Pen", exact: true }).click();
  return {
    square: async () => {
      const b = (await img.boundingBox())!;
      return { x: b.x + (b.width * 302) / 400, y: b.y + (b.height * 102) / 300 };
    },
    centre: async () => {
      const b = (await img.boundingBox())!;
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    },
  };
}

async function openOverlay(page: Page): Promise<Editor> {
  await withImage(page);
  await page.getByRole("button", { name: "Overlay", exact: true }).click();
  await page.getByRole("button", { name: "Start", exact: true }).click();
  const area = page.locator("[data-overlay-canvas]");
  const square = () => area.evaluate((el) => {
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
        return { x: r.left + (sx / n + 0.5) / k, y: r.top + (sy / n + 0.5) / k };
      }
    }
    return null;
  });
  await expect.poll(square).not.toBeNull();
  return {
    square: async () => (await square())!,
    centre: async () => {
      const b = (await area.boundingBox())!;
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    },
  };
}

const editors = { "mark-up editor": openMarkup, "overlay editor": openOverlay };

/** Wait for the square to stop moving (the view settles after the modal opens). */
async function settled(ed: Editor): Promise<Pt> {
  let last = await ed.square();
  await expect.poll(async () => {
    const p = await ed.square();
    const same = Math.abs(p.x - last.x) < 0.01 && Math.abs(p.y - last.y) < 0.01;
    last = p;
    return same;
  }).toBe(true);
  return last;
}

async function drag(page: Page, from: Pt, by: Pt, button: "left" | "middle" = "left") {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down({ button });
  await page.mouse.move(from.x + by.x / 2, from.y + by.y / 2, { steps: 3 });
  await page.mouse.move(from.x + by.x, from.y + by.y, { steps: 3 });
  await page.mouse.up({ button });
}

for (const [name, open] of Object.entries(editors)) {
  test.describe(name, () => {
    test("the plain wheel pans by the wheel delta", async ({ page }) => {
      const ed = await open(page);
      const s0 = await settled(ed);
      await page.mouse.move(s0.x + 30, s0.y + 30);
      await page.mouse.wheel(0, 100);
      await expect.poll(async () => (await ed.square()).y).toBeCloseTo(s0.y - 100, -0.5);
      const s1 = await ed.square();
      expect(Math.abs(s1.y - (s0.y - 100))).toBeLessThan(1.5);
      expect(Math.abs(s1.x - s0.x)).toBeLessThan(1.5);
    });

    const presses: [string, (page: Page, from: Pt, by: Pt) => Promise<void>][] = [
      ["Space+drag", async (page, from, by) => {
        await page.keyboard.down("Space");
        await drag(page, from, by);
        await page.keyboard.up("Space");
      }],
      ["middle-drag", (page, from, by) => drag(page, from, by, "middle")],
      ["Ctrl+drag", async (page, from, by) => {
        await page.keyboard.down("Control");
        await drag(page, from, by);
        await page.keyboard.up("Control");
      }],
    ];
    for (const [label, press] of presses) {
      test(`${label} moves the picture by the drag`, async ({ page }) => {
        const ed = await open(page);
        const s0 = await settled(ed);
        const c = await ed.centre();
        await press(page, c, { x: 60, y: 40 });
        await expect.poll(async () => (await ed.square()).x).toBeGreaterThan(s0.x + 50);
        const s1 = await ed.square();
        expect(Math.abs(s1.x - (s0.x + 60))).toBeLessThan(1.5);
        expect(Math.abs(s1.y - (s0.y + 40))).toBeLessThan(1.5);
      });
    }

    test("zoom-out stops at half of Fit", async ({ page }) => {
      const ed = await open(page);
      const s0 = await settled(ed);
      const dist = async () => {
        const [s, c] = [await ed.square(), await ed.centre()];
        return Math.hypot(s.x - c.x, s.y - c.y);
      };
      const d0 = Math.hypot(s0.x - (await ed.centre()).x, s0.y - (await ed.centre()).y);
      const out = page.getByRole("button", { name: "−", exact: true });
      for (let i = 0; i < 5; i++) await out.click();
      await expect.poll(dist).toBeLessThan(d0 * 0.55);
      const d5 = await dist();
      expect(Math.abs(d5 / d0 - 0.5)).toBeLessThan(0.03);
      await out.click();
      await settled(ed);
      expect(Math.abs((await dist()) - d5)).toBeLessThan(0.5);
    });
  });
}

test("mark-up editor: typing a space into a text mark does not pan", async ({ page }) => {
  const ed = await openMarkup(page);
  const s0 = await settled(ed);
  await page.getByRole("button", { name: "Text", exact: true }).click();
  const c = await ed.centre();
  await page.mouse.click(c.x, c.y);
  const box = page.getByPlaceholder("Text, then Ctrl/⌘+Enter");
  await expect(box).toBeFocused();
  await page.keyboard.type("a b");
  await expect(box).toHaveValue("a b");
  const s1 = await ed.square();
  expect(Math.abs(s1.x - s0.x)).toBeLessThan(0.5);
  expect(Math.abs(s1.y - s0.y)).toBeLessThan(0.5);
});
