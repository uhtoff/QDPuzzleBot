// Several jigsaw pieces at once in mark-up: Shift+click adds or takes out a piece, a box dragged
// on empty board takes every piece it touches, a group moves together from any of its pieces
// (locked ones stay), and the group's bar locks, unlocks or removes them all. The fake answers
// the markup routes as the server does: each write's "markup" event, a 409 for a locked piece.
import type { Locator, Page } from "@playwright/test";
import { DUCK_POND, type FakeApi } from "./fakeApi";
import { expect, openBoard, openDrawer, png, still, test } from "./helpers";

const BOARD = 9201, A = 9202, B = 9203, C = 9204;

function seed(api: FakeApi) {
  api.media.set(BOARD, png(400, 300, { x: 300, y: 100, s: 4 }, [0xf1, 0xf3, 0xf5]));
  api.media.set(A, png(100, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(B, png(100, 100, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.media.set(C, png(100, 100, { x: 10, y: 10, s: 20 }, [0x8c, 0xe9, 0x9a]));
  api.puzzleImages.set(DUCK_POND, [BOARD, A, B, C].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
}

const editor = (page: Page) => page.getByRole("dialog").filter({ has: page.locator(`img[src="/api/media/${BOARD}"][draggable=false]`) });
const boardImg = (page: Page) => editor(page).locator(`img[src="/api/media/${BOARD}"][draggable=false]`).first();
const pieceEl = (page: Page, id: number) => page.locator(`[data-piece="${id}"]:not([data-board-thumb] *)`);
const selectedEls = (page: Page) => page.locator(`[data-piece][data-selected="true"]:not([data-board-thumb] *)`);
const bar = (page: Page) => editor(page).locator("[data-piece-group-bar]");

async function centreOf(el: Locator) {
  const r = (await el.boundingBox())!;
  return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
}
async function drag(page: Page, from: { x: number; y: number }, dx: number, dy: number) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + dx / 2, from.y + dy / 2, { steps: 4 });
  await page.mouse.move(from.x + dx, from.y + dy, { steps: 4 });
  await page.mouse.up();
}
/** A request made after everything the page has already sent, answered (see jigsaw-pieces). */
async function fence(page: Page) {
  await page.evaluate(() => fetch("/api/auth/site").then((r) => r.text()));
}
const pointsOf = (api: FakeApi, id: number) => api.marksOn(BOARD).find((m) => m.id === id)!.shape.points[0];
const selectedIds = async (page: Page) =>
  (await selectedEls(page).evaluateAll((els) => els.map((el) => Number(el.getAttribute("data-piece"))))).sort((x, y) => x - y);

/** The editor on the board with three pieces (a, b, c) laid out in a grid, the Move tool out, nothing selected. */
async function openWithThree(page: Page, api: FakeApi) {
  seed(api);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByTitle("Mark up").first().click();
  const img = boardImg(page);
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
  await still(img);
  await page.getByRole("button", { name: "Add pieces" }).click();
  const picker = page.getByRole("dialog", { name: "Add pieces" });
  await picker.getByRole("checkbox", { name: "Select all" }).check();
  await picker.getByRole("button", { name: "Add 3 pieces" }).click();
  await expect.poll(() => api.marksOn(BOARD).length).toBe(3);
  const marks = api.marksOn(BOARD);
  for (const m of marks) await expect(pieceEl(page, m.id)).toHaveAttribute("data-alpha-ready", "true");
  await page.getByRole("button", { name: "Move", exact: true }).click();
  return marks;
}

test("Shift+click adds and takes out pieces; dragging one of the group moves them all by the same amount", async ({ page, api }) => {
  const [a, b, c] = await openWithThree(page, api);
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, a.id))) as [number, number]);
  expect(await selectedIds(page)).toEqual([a.id]);
  await expect(editor(page).locator("[data-handle]")).toHaveCount(5); // one piece: its handles

  await page.keyboard.down("Shift");
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, c.id))) as [number, number]);
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, b.id))) as [number, number]);
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, b.id))) as [number, number]); // out again
  await page.keyboard.up("Shift");
  expect(await selectedIds(page)).toEqual([a.id, c.id]);
  // Several: no handles, and the group's bar says how many.
  await expect(editor(page).locator("[data-handle]")).toHaveCount(0);
  await expect(bar(page).getByText("2 pieces")).toBeVisible();
  await fence(page);
  const before = api.mutations().length; // Shift+click saved nothing

  await drag(page, await centreOf(pieceEl(page, c.id)), -30, 40);
  await expect.poll(() => api.mutations().length).toBe(before + 2);
  const moved = (id: number, from: [number, number]) => { const p = pointsOf(api, id); return [p[0] - from[0], p[1] - from[1]]; };
  const [da, db, dc] = [moved(a.id, a.shape.points[0]), moved(b.id, b.shape.points[0]), moved(c.id, c.shape.points[0])];
  expect(db).toEqual([0, 0]); // the one left out stays
  expect(dc[0]).toBeLessThan(-0.01);
  expect(dc[1]).toBeGreaterThan(0.01);
  expect(da[0]).toBeCloseTo(dc[0], 3);
  expect(da[1]).toBeCloseTo(dc[1], 3);
  // Both are still selected after the move, and on screen where they were saved.
  expect(await selectedIds(page)).toEqual([a.id, c.id]);
  const r = (await boardImg(page).boundingBox())!;
  const pa = pointsOf(api, a.id), ca = await centreOf(pieceEl(page, a.id));
  expect(Math.abs(ca.x - (r.x + pa[0] * r.width))).toBeLessThan(1);
  expect(Math.abs(ca.y - (r.y + pa[1] * r.height))).toBeLessThan(1);

  // A plain click on one of them, with no move, leaves that one alone selected.
  await page.mouse.click(ca.x, ca.y);
  expect(await selectedIds(page)).toEqual([a.id]);
  // Escape lets go of the selection and keeps the editor open.
  await page.keyboard.press("Escape");
  expect(await selectedIds(page)).toEqual([]);
  await expect(editor(page)).toBeVisible();
});

test("a box dragged on empty board selects the pieces it touches; Shift adds to the selection; a click on empty board deselects", async ({ page, api }) => {
  const [a, b, c] = await openWithThree(page, api);
  const ra = (await pieceEl(page, a.id).boundingBox())!, rb = (await pieceEl(page, b.id).boundingBox())!;
  const rc = (await pieceEl(page, c.id).boundingBox())!;
  // From above-left of a to the middle of b: takes a and b, not c.
  const from = { x: ra.x - 12, y: ra.y - 12 };
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(rb.x + rb.width / 2, rb.y + rb.height / 2, { steps: 5 });
  await expect(editor(page).locator("[data-piece-marquee]")).toBeVisible();
  await page.mouse.up();
  await expect(editor(page).locator("[data-piece-marquee]")).toHaveCount(0);
  expect(await selectedIds(page)).toEqual([a.id, b.id]);
  await expect(bar(page).getByText("2 pieces")).toBeVisible();

  // Shift + a box round c adds it.
  await page.keyboard.down("Shift");
  await page.mouse.move(rc.x + rc.width + 12, rc.y + rc.height + 12);
  await page.mouse.down();
  await page.mouse.move(rc.x + rc.width / 2, rc.y + rc.height / 2, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.up("Shift");
  expect(await selectedIds(page)).toEqual([a.id, b.id, c.id]);
  await expect(bar(page).getByText("3 pieces")).toBeVisible();

  // Nothing was saved by selecting.
  await fence(page);
  expect(api.mutations().filter((m) => m.method !== "POST")).toEqual([]);
  // A click on empty board lets go of them all.
  await page.mouse.click(from.x, from.y);
  expect(await selectedIds(page)).toEqual([]);
});

test("Lock all, a locked piece stays put when the group moves, Unlock all, and Remove takes the unlocked ones", async ({ page, api }) => {
  const [a, b, c] = await openWithThree(page, api);
  // Lock b on its own.
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, b.id))) as [number, number]);
  await editor(page).getByRole("button", { name: "Lock", exact: true }).click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.locked).toBe(true);

  // Select all three with a box round the lot (they sit in a grid), and drag from a: a and c
  // move, b does not, and nothing is sent for b.
  const rs = await Promise.all([a, b, c].map(async (m) => (await pieceEl(page, m.id).boundingBox())!));
  await page.mouse.move(Math.min(...rs.map((r) => r.x)) - 12, Math.min(...rs.map((r) => r.y)) - 12);
  await page.mouse.down();
  await page.mouse.move(Math.max(...rs.map((r) => r.x + r.width)) + 12, Math.max(...rs.map((r) => r.y + r.height)) + 12, { steps: 5 });
  await page.mouse.up();
  expect(await selectedIds(page)).toEqual([a.id, b.id, c.id]);
  await fence(page);
  const before = api.mutations().length;
  await drag(page, await centreOf(pieceEl(page, a.id)), 20, 50);
  await expect.poll(() => api.mutations().length).toBe(before + 2);
  expect(pointsOf(api, b.id)).toEqual(b.shape.points[0]);
  expect(pointsOf(api, a.id)[1]).toBeGreaterThan(a.shape.points[0][1] + 0.01);
  expect(pointsOf(api, c.id)[1] - c.shape.points[0][1]).toBeCloseTo(pointsOf(api, a.id)[1] - a.shape.points[0][1], 3);

  // Lock all locks the two still unlocked; then the button offers Unlock all, and Remove is held.
  await bar(page).getByRole("button", { name: "Lock all" }).click();
  await expect.poll(() => api.marksOn(BOARD).map((m) => m.shape.locked)).toEqual([true, true, true]);
  await expect(bar(page).getByRole("button", { name: "Remove" })).toBeDisabled();
  await bar(page).getByRole("button", { name: "Unlock all" }).click();
  await expect.poll(() => api.marksOn(BOARD).map((m) => m.shape.locked)).toEqual([false, false, false]);

  // Lock c alone again, select all, Remove: a and b go, c stays and stays selected.
  await page.keyboard.press("Escape");
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, c.id))) as [number, number]);
  await editor(page).getByRole("button", { name: "Lock", exact: true }).click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === c.id)!.shape.locked).toBe(true);
  await page.keyboard.down("Shift");
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, a.id))) as [number, number]);
  await page.mouse.click(...Object.values(await centreOf(pieceEl(page, b.id))) as [number, number]);
  await page.keyboard.up("Shift");
  await expect(bar(page).getByText("3 pieces")).toBeVisible();
  await bar(page).getByRole("button", { name: "Remove" }).click();
  await expect.poll(() => api.marksOn(BOARD).map((m) => m.id)).toEqual([c.id]);
  expect(await selectedIds(page)).toEqual([c.id]);
  await expect(pieceEl(page, a.id)).toHaveCount(0);
});

test("a page selection lying over the board does not turn a piece drag into the browser's own drag", async ({ page, api }) => {
  const [a] = await openWithThree(page, api);
  // What a double-click near the board, or a Shift+click, can leave behind: a selection over the editor.
  await editor(page).evaluate((el) => {
    document.getSelection()!.selectAllChildren(el);
    (window as unknown as { dragStarts: number }).dragStarts = 0;
    document.addEventListener("dragstart", () => { (window as unknown as { dragStarts: number }).dragStarts += 1; }, true);
  });
  const before = api.mutations().length;
  await drag(page, await centreOf(pieceEl(page, a.id)), 40, 30);
  await expect.poll(() => api.mutations().length).toBe(before + 1);
  expect(pointsOf(api, a.id)[0]).toBeGreaterThan(a.shape.points[0][0] + 0.01);
  expect(await page.evaluate(() => (window as unknown as { dragStarts: number }).dragStarts)).toBe(0);
});
