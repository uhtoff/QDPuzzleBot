// A board that grows: a piece dropped past the board's edge makes the board bigger on that side
// (drawn in a flat board's own colour, with spare room), without moving what is on screen; the
// next drag can go further; Fit shows the whole grown board; and it shrinks back when the piece
// comes back in. The picture itself is never changed. The fake stores what the page sends; the
// range the server accepts is covered by tests/test_markup_shape.py.
import type { Locator, Page } from "@playwright/test";
import { DUCK_POND, type FakeApi } from "./fakeApi";
import { expect, openBoard, openDrawer, png, still, test } from "./helpers";

const BOARD = 9201, PIECE = 9202;

function seed(api: FakeApi, board: Buffer) {
  api.media.set(BOARD, board);
  api.media.set(PIECE, png(100, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.puzzleImages.set(DUCK_POND, [BOARD, PIECE].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
}
/** A flat light grey board, as New jigsaw makes. */
const PLAIN = png(400, 300, { x: 0, y: 0, s: 0 }, [0xd9, 0xd9, 0xd9]);
/** A picture that is not one colour: white with a large red block. */
const PHOTO = png(400, 300, { x: 100, y: 60, s: 120 });

const editor = (page: Page) => page.getByRole("dialog").filter({ has: page.locator(`img[src="/api/media/${BOARD}"][draggable=false]`) });
const boardImg = (page: Page) => editor(page).locator(`img[src="/api/media/${BOARD}"][draggable=false]`).first();
const pieceEl = (page: Page, id: number) => page.locator(`[data-piece="${id}"]:not([data-board-thumb] *)`);
const grown = (page: Page) => editor(page).locator("[data-board-grown]");
const margin = (page: Page) => editor(page).locator("[data-board-margin]");
const box = async (el: Locator) => (await el.boundingBox())!;

async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move((from.x + to.x) / 2, (from.y + to.y) / 2, { steps: 4 });
  await page.mouse.move(to.x, to.y, { steps: 4 });
  await page.mouse.up();
}
const centre = (r: { x: number; y: number; width: number; height: number }) => ({ x: r.x + r.width / 2, y: r.y + r.height / 2 });
const pieceY = (api: FakeApi) => api.marksOn(BOARD)[0].shape.points[0][1];

/** The editor on the board with one piece in the middle and the Move tool out. */
async function openWithPiece(page: Page, api: FakeApi, board: Buffer) {
  seed(api, board);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByTitle("Mark up").first().click();
  const img = boardImg(page);
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
  await still(img);
  await page.getByRole("button", { name: "Add pieces" }).click();
  const picker = page.getByRole("dialog", { name: "Add pieces" });
  await picker.getByRole("checkbox", { name: "Select all" }).check();
  await picker.getByRole("button", { name: "Add 1 piece", exact: true }).click();
  await expect.poll(() => api.marksOn(BOARD).length).toBe(1);
  const [m] = api.marksOn(BOARD);
  await expect(pieceEl(page, m.id)).toHaveAttribute("data-alpha-ready", "true");
  await page.getByRole("button", { name: "Move", exact: true }).click();
  return m;
}

test("a piece dropped past the bottom grows the board there, in its colour, without moving the view; it shrinks back", async ({ page, api }) => {
  const m = await openWithPiece(page, api, PLAIN);
  const img0 = await box(boardImg(page));
  const margin0 = await box(margin(page));
  // Not grown yet: the margin is the picture's own quarter, and there is no grown board.
  await expect(grown(page)).toHaveCount(0);
  expect(margin0.height).toBeCloseTo(img0.height * 1.5, 0);

  // Drag it as far down as the window allows: the first drop stops at the margin's edge.
  const frame = await box(editor(page));
  await drag(page, centre(await box(pieceEl(page, m.id))), { x: img0.x + img0.width / 2, y: frame.y + frame.height - 4 });
  await expect.poll(() => pieceY(api)).toBeCloseTo(1.25, 3);

  // The board has grown downwards to hold it, with a quarter board of spare room under the piece.
  await expect(grown(page)).toHaveCount(1);
  const g = await box(grown(page)), p = await box(pieceEl(page, m.id));
  expect(g.y).toBeCloseTo(img0.y, 0);
  expect(g.x).toBeCloseTo(img0.x, 0);
  expect(g.width).toBeCloseTo(img0.width, 0); // only the side the piece passed
  expect(g.y + g.height).toBeCloseTo(p.y + p.height + 0.25 * img0.height, 0);
  await expect(grown(page)).toHaveCSS("background-color", "rgb(217, 217, 217)");
  // The margin now lies a quarter board beyond the grown board.
  const margin1 = await box(margin(page));
  expect(margin1.y + margin1.height).toBeCloseTo(g.y + g.height + 0.25 * img0.height, 0);
  expect(margin1.y).toBeCloseTo(margin0.y, 0);
  // Nothing on screen moved: the picture is exactly where it was.
  expect(await box(boardImg(page))).toEqual(img0);

  // Fit shows the whole grown board, margin and all, inside the editor's frame.
  await editor(page).getByRole("button", { name: "Fit (F)" }).click();
  await still(boardImg(page));
  const frameOf = await box(editor(page).locator("[data-markup-frame]"));
  const f = await box(margin(page));
  expect(f.y).toBeGreaterThanOrEqual(frame.y - 1);
  expect(f.y + f.height).toBeLessThanOrEqual(frame.y + frame.height + 1);
  const img1 = await box(boardImg(page));
  expect(img1.height).toBeLessThanOrEqual(img0.height); // never zoomed in to fit
  // Centred: as much room above the margin as below it.
  expect(f.y - frameOf.y).toBeCloseTo(frameOf.y + frameOf.height - (f.y + f.height), 0);

  // The next drag goes further than the first could: to the grown board's own margin.
  const f2 = await box(margin(page));
  await drag(page, centre(await box(pieceEl(page, m.id))), { x: img1.x + img1.width / 2, y: f2.y + f2.height + 40 });
  await expect.poll(() => pieceY(api)).toBeGreaterThan(1.4);

  // It is now out of sight below the frame; Fit brings the bigger board into view again.
  await editor(page).getByRole("button", { name: "Fit (F)" }).click();
  await still(boardImg(page));
  const far = await box(pieceEl(page, m.id));
  expect(far.y + far.height).toBeLessThanOrEqual(frameOf.y + frameOf.height);

  // Back onto the picture: the board is its own size again.
  const img2 = await box(boardImg(page));
  await drag(page, centre(await box(pieceEl(page, m.id))), centre(img2));
  await expect.poll(() => pieceY(api)).toBeLessThan(0.7);
  await expect(grown(page)).toHaveCount(0);
  const margin2 = await box(margin(page));
  expect(margin2.height).toBeCloseTo((await box(boardImg(page))).height * 1.5, 0);
});

test("a board that is already grown opens with the whole of it in view", async ({ page, api }) => {
  seed(api, PLAIN);
  // Saved by somebody earlier: a piece two board-heights below the picture.
  api.marks.set(BOARD, [{ id: 71, media_id: BOARD, kind: "piece", text: null, style: {},
    shape: { points: [[0.5, 3]], media: PIECE, w: 0.25, ar: 1, rot: 0, locked: false } }] as never);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByTitle("Mark up").first().click();
  const img = boardImg(page);
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
  await expect(grown(page)).toHaveCount(1);
  await still(img);
  const frame = await box(editor(page));
  const m = await box(margin(page)), p = await box(pieceEl(page, 71));
  expect(m.y + m.height).toBeLessThanOrEqual(frame.y + frame.height + 1);
  expect(p.y + p.height).toBeLessThanOrEqual(frame.y + frame.height);
  expect(m.y).toBeGreaterThanOrEqual(frame.y - 1);
});

test("on a picture that is not one colour the working area grows but is not painted", async ({ page, api }) => {
  const m = await openWithPiece(page, api, PHOTO);
  const img0 = await box(boardImg(page)), frame = await box(editor(page)), margin0 = await box(margin(page));
  await drag(page, centre(await box(pieceEl(page, m.id))), { x: img0.x + img0.width / 2, y: frame.y + frame.height - 4 });
  await expect.poll(() => pieceY(api)).toBeCloseTo(1.25, 3);
  await expect.poll(async () => (await box(margin(page))).height).toBeGreaterThan(margin0.height + 10);
  await expect(grown(page)).toHaveCount(0);
});
