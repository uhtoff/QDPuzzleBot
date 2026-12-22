// Add images in the overlay editor: the same choice as Add pieces. The puzzle's pictures can be
// ticked as layers after Start, and pictures come from the computer as files, a folder or a zip.
// Nothing is uploaded: the overlay's pictures stay in the browser until Save to puzzle.
import { zipSync } from "fflate";
import type { Page } from "@playwright/test";
import { DUCK_POND, type FakeApi } from "./fakeApi";
import { expect, openBoard, openDrawer, png, test } from "./helpers";

const BOARD = 9201, WIDE = 9202, TALL = 9203;

function seed(api: FakeApi) {
  api.media.set(BOARD, png(400, 300, { x: 300, y: 100, s: 4 }, [0xf1, 0xf3, 0xf5]));
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(TALL, png(100, 200, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.puzzleImages.set(DUCK_POND, [BOARD, WIDE, TALL].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
}

const upload = (name: string, data: Buffer) => ({ name, mimeType: name.endsWith(".png") ? "image/png" : "text/plain", buffer: data });
const piecePng = (w: number) => png(w, 80, { x: 4, y: 4, s: 8 }, [0x74, 0xc0, 0xfc]);

const overlay = (page: Page) => page.getByRole("dialog", { name: "Overlay", exact: true });
/** The layer list's names, top layer first, the background last. */
const layerNames = (page: Page) => overlay(page).locator("[data-overlay-layer-name]");
const adder = (page: Page) => page.getByRole("dialog", { name: "Add images", exact: true });

/** The overlay, started with Puzzle image 1 as the background and no layers. */
async function startOverlay(page: Page, api: FakeApi) {
  seed(api);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "Overlay", exact: true }).click();
  await overlay(page).getByRole("button", { name: "Start" }).click();
  await expect(layerNames(page)).toHaveText(["Puzzle image 1"]);
  await expect(overlay(page).getByText("Loading the picture…")).toHaveCount(0);
}

test("Add images offers the puzzle's pictures and files together, and adds them as layers without uploading", async ({ page, api }) => {
  await startOverlay(page, api);
  await overlay(page).getByRole("button", { name: "Add images" }).click();
  const dialog = adder(page);
  // Every picture is offered as a layer, the one already in use included; none as a background.
  await expect(dialog.getByRole("checkbox", { name: "Layer" })).toHaveCount(3);
  await expect(dialog.getByRole("radio", { name: "Background" })).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "Add", exact: true })).toBeDisabled();

  await dialog.getByRole("checkbox", { name: "Layer" }).nth(2).check(); // Puzzle image 3
  await dialog.getByLabel("Image files", { exact: true }).setInputFiles([upload("b.png", piecePng(200)), upload("a.png", piecePng(100))]);
  await expect(dialog.getByText(/^[ab]\.png$/)).toHaveText(["a.png", "b.png"]); // name order, not the order picked
  await dialog.getByRole("checkbox", { name: "b.png" }).uncheck();
  await dialog.getByRole("button", { name: "Add 2 images" }).click();

  await expect(dialog).toBeHidden();
  // The puzzle's picture first, then the file, each above the last; the unticked file is left out.
  await expect(layerNames(page)).toHaveText(["a.png", "Puzzle image 3", "Puzzle image 1"]);
  // Stays in the browser: nothing was sent, and the puzzle's own pictures are as they were.
  expect(api.requests.some((r) => r.method === "POST")).toBe(false);
  expect(api.puzzleImages.get(DUCK_POND)!.map((i) => i.media_id)).toEqual([BOARD, WIDE, TALL]);
});

test("Add images from a zip lists its pictures only, in name order, and adds the ticked ones", async ({ page, api }) => {
  await startOverlay(page, api);
  await overlay(page).getByRole("button", { name: "Add images" }).click();
  const dialog = adder(page);
  const zip = Buffer.from(zipSync({
    "set/piece10.png": piecePng(300), "set/piece2.png": piecePng(200),
    "set/notes.txt": Buffer.from("hello"), "__MACOSX/set/._piece2.png": Buffer.from("junk"),
  }));
  await dialog.getByLabel("Image zip", { exact: true }).setInputFiles(upload("pieces.zip", zip));
  await expect(dialog.getByText(/^piece\d+\.png$/)).toHaveText(["piece2.png", "piece10.png"]);
  await dialog.getByRole("button", { name: "Add 2 images" }).click();
  await expect(layerNames(page)).toHaveText(["piece10.png", "piece2.png", "Puzzle image 1"]);
  expect(api.requests.some((r) => r.method === "POST")).toBe(false);
});

test("a picture already in the overlay can be added again, and Cancel adds nothing", async ({ page, api }) => {
  await startOverlay(page, api);
  await overlay(page).getByRole("button", { name: "Add images" }).click();
  await adder(page).getByRole("checkbox", { name: "Select all" }).check();
  await adder(page).getByRole("button", { name: "Cancel" }).click();
  await expect(adder(page)).toBeHidden();
  await expect(layerNames(page)).toHaveText(["Puzzle image 1"]);

  // A new opening starts with nothing ticked.
  await overlay(page).getByRole("button", { name: "Add images" }).click();
  await expect(adder(page).getByRole("button", { name: "Add", exact: true })).toBeDisabled();
  await adder(page).getByRole("checkbox", { name: "Layer" }).first().check(); // Puzzle image 1, the background
  await adder(page).getByRole("button", { name: "Add 1 image" }).click();
  await expect(layerNames(page)).toHaveText(["Puzzle image 1", "Puzzle image 1"]);
});

test("a tall picture's card is no taller than a wide one's, in the first step and in Add images", async ({ page, api }) => {
  seed(api);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "Overlay", exact: true }).click();
  // WIDE is 200x100 and TALL 100x200: left to their own shape in a card, TALL's preview is four times the height.
  const heights = (dialog: ReturnType<typeof overlay>) => Promise.all([WIDE, TALL].map((id) =>
    dialog.locator(`img[src="/api/media/${id}"]`).evaluate((el) => el.getBoundingClientRect().height)));
  await expect(overlay(page).getByRole("button", { name: "Start" })).toBeEnabled();
  expect(await heights(overlay(page))).toEqual([140, 140]);
  await overlay(page).getByRole("button", { name: "Start" }).click();
  await overlay(page).getByRole("button", { name: "Add images" }).click();
  await expect(adder(page).getByRole("checkbox", { name: "Layer" })).toHaveCount(3);
  expect(await heights(adder(page))).toEqual([140, 140]);
});
