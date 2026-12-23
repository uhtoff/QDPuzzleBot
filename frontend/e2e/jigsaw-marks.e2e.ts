// Ink with pieces: a box or Shift+click selects lines, text and stamps as well as pieces, a group
// moves them all by one delta, and Remove takes the marks too. And the grown part of a board can
// be drawn on and erased like the rest. The fake stores what the page sends; the range the
// server accepts is covered by tests/test_markup_shape.py.
import type { Locator, Page } from "@playwright/test";
import { DUCK_POND, type FakeApi } from "./fakeApi";
import { expect, openBoard, openDrawer, png, still, test } from "./helpers";

const BOARD = 9201, PIECE = 9202;
const PLAIN = png(400, 300, { x: 0, y: 0, s: 0 }, [0xd9, 0xd9, 0xd9]);

function seed(api: FakeApi, pieceAt: [number, number]) {
  api.media.set(BOARD, PLAIN);
  api.media.set(PIECE, png(100, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.puzzleImages.set(DUCK_POND, [BOARD, PIECE].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
  api.marks.set(BOARD, [{ id: 71, media_id: BOARD, kind: "piece", text: null, style: {},
    shape: { points: [pieceAt], media: PIECE, w: 0.25, ar: 1, rot: 0, locked: false } }] as never);
}

const editor = (page: Page) => page.getByRole("dialog").filter({ has: page.locator(`img[src="/api/media/${BOARD}"][draggable=false]`) });
const boardImg = (page: Page) => editor(page).locator(`img[src="/api/media/${BOARD}"][draggable=false]`).first();
const pieceEl = (page: Page, id: number) => page.locator(`[data-piece="${id}"]:not([data-board-thumb] *)`);
const bar = (page: Page) => editor(page).locator("[data-piece-group-bar]");
const box = async (el: Locator) => (await el.boundingBox())!;
const tool = (page: Page, name: string) => editor(page).getByRole("button", { name, exact: true });

async function open(page: Page) {
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByTitle("Mark up").first().click();
  const img = boardImg(page);
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
  await still(img);
  await expect(pieceEl(page, 71)).toHaveAttribute("data-alpha-ready", "true");
}
async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move((from.x + to.x) / 2, (from.y + to.y) / 2, { steps: 4 });
  await page.mouse.move(to.x, to.y, { steps: 4 });
  await page.mouse.up();
}
/** A point on screen for normalised board coordinates. */
async function at(page: Page, x: number, y: number) {
  const r = await box(boardImg(page));
  return { x: r.x + x * r.width, y: r.y + y * r.height };
}
const marksOf = (api: FakeApi, kind: string) => api.marksOn(BOARD).filter((m) => m.kind === kind);

test("a box takes a line drawn on a piece as well as the piece, and dragging the piece moves both by the same amount", async ({ page, api }) => {
  seed(api, [0.5, 0.5]);
  await open(page);
  // A line across the piece, and a second one well away from it.
  await tool(page, "Line").click();
  await drag(page, await at(page, 0.42, 0.45), await at(page, 0.58, 0.55));
  await drag(page, await at(page, 0.05, 0.9), await at(page, 0.15, 0.95));
  await expect.poll(() => marksOf(api, "line").length).toBe(2);
  const [on, away] = marksOf(api, "line");
  const piece0 = api.marksOn(BOARD).find((m) => m.id === 71)!;

  await tool(page, "Move").click();
  // A box round the piece (it is 0.25 wide, so from 0.3 to 0.7 covers it): piece and the line on it.
  await drag(page, await at(page, 0.3, 0.2), await at(page, 0.7, 0.8));
  await expect(bar(page).getByText("1 piece, 1 mark")).toBeVisible();
  await expect(editor(page).locator(`[data-mark-selected="${on.id}"]`)).toHaveCount(1);
  await expect(editor(page).locator(`[data-mark-selected="${away.id}"]`)).toHaveCount(0);
  // A group that holds ink still locks its piece only.
  await expect(bar(page).getByRole("button", { name: "Lock all" })).toBeVisible();

  const before = api.mutations().length;
  // Pick the group up by the piece, away from the line.
  await drag(page, await at(page, 0.5, 0.4), await at(page, 0.6, 0.6));
  await expect.poll(() => api.mutations().length).toBe(before + 2);
  const piece1 = api.marksOn(BOARD).find((m) => m.id === 71)!;
  const on1 = api.marksOn(BOARD).find((m) => m.id === on.id)!;
  const dx = piece1.shape.points[0][0] - piece0.shape.points[0][0], dy = piece1.shape.points[0][1] - piece0.shape.points[0][1];
  expect(dx).toBeGreaterThan(0.05);
  expect(dy).toBeGreaterThan(0.1);
  on.shape.points.forEach(([x, y], i) => {
    expect(on1.shape.points[i][0] - x).toBeCloseTo(dx, 3);
    expect(on1.shape.points[i][1] - y).toBeCloseTo(dy, 3);
  });
  // The line that was not selected has not moved.
  expect(api.marksOn(BOARD).find((m) => m.id === away.id)!.shape.points).toEqual(away.shape.points);
  // Both are still selected, so the group can be moved again.
  await expect(bar(page).getByText("1 piece, 1 mark")).toBeVisible();
});

test("Shift+click selects marks on their own: no lock button, and Remove takes them", async ({ page, api }) => {
  seed(api, [0.8, 0.2]);
  await open(page);
  await tool(page, "Line").click();
  await drag(page, await at(page, 0.1, 0.3), await at(page, 0.3, 0.3));
  await drag(page, await at(page, 0.1, 0.6), await at(page, 0.3, 0.6));
  await expect.poll(() => marksOf(api, "line").length).toBe(2);
  const [a, b] = marksOf(api, "line");
  await tool(page, "Move").click();
  await page.keyboard.down("Shift");
  await page.mouse.click(...Object.values(await at(page, 0.2, 0.3)) as [number, number]);
  await expect(bar(page).getByText("1 mark")).toBeVisible();
  await page.mouse.click(...Object.values(await at(page, 0.2, 0.6)) as [number, number]);
  await page.keyboard.up("Shift");
  await expect(bar(page).getByText("2 marks")).toBeVisible();
  await expect(bar(page).getByRole("button", { name: /Lock all|Unlock all/ })).toHaveCount(0);
  await expect(editor(page).locator("[data-mark-selected]")).toHaveCount(2);

  // The two lines move together from either of them.
  const before = api.mutations().length;
  await drag(page, await at(page, 0.2, 0.3), await at(page, 0.3, 0.35));
  await expect.poll(() => api.mutations().length).toBe(before + 2);
  const a1 = api.marksOn(BOARD).find((m) => m.id === a.id)!, b1 = api.marksOn(BOARD).find((m) => m.id === b.id)!;
  expect(a1.shape.points[0][0] - a.shape.points[0][0]).toBeCloseTo(b1.shape.points[0][0] - b.shape.points[0][0], 3);
  expect(a1.shape.points[0][1]).toBeGreaterThan(a.shape.points[0][1] + 0.02);

  await bar(page).getByRole("button", { name: "Remove" }).click();
  await expect.poll(() => marksOf(api, "line").length).toBe(0);
  expect(api.marksOn(BOARD).map((m) => m.id)).toEqual([71]); // the piece was not selected
});

test("the grown part of a board can be drawn on and erased, and a mark there keeps the board grown", async ({ page, api }) => {
  // A piece two board-heights down: the board opens grown, with all of it in view.
  seed(api, [0.5, 2]);
  await open(page);
  const grown = editor(page).locator("[data-board-grown]");
  await expect(grown).toHaveCount(1);
  await tool(page, "Line").click();
  // Well below the picture and its own band (which ends at 1.25).
  await drag(page, await at(page, 0.2, 1.6), await at(page, 0.4, 1.7));
  await expect.poll(() => marksOf(api, "line").length).toBe(1);
  const [line] = marksOf(api, "line");
  expect(line.shape.points[0][1]).toBeCloseTo(1.6, 1);
  expect(line.shape.points[1][1]).toBeCloseTo(1.7, 1);

  // Take the piece off the board: the line alone keeps it grown, just far enough for its band.
  await tool(page, "Move").click();
  await page.mouse.click(...Object.values(await at(page, 0.5, 2)) as [number, number]);
  await editor(page).getByRole("button", { name: "Remove", exact: true }).click();
  await expect.poll(() => marksOf(api, "piece").length).toBe(0);
  await expect(grown).toHaveCount(1);
  const img = await box(boardImg(page)), g = await box(grown);
  expect((g.y + g.height - img.y) / img.height).toBeCloseTo(line.shape.points[1][1] - 0.25, 1);

  // Erase it there: the board is its own size again.
  await tool(page, "Erase").click();
  await drag(page, await at(page, 0.3, 1.55), await at(page, 0.3, 1.75));
  await expect.poll(() => marksOf(api, "line").length).toBe(0);
  await expect(grown).toHaveCount(0);
});
