// Jigsaw pieces in the mark-up editor: Add pieces places the puzzle's other pictures on the one
// being marked up; the Move tool drags, and a piece can be locked (drags and Remove refused,
// the Eraser never takes it) and unlocked. The fake answers the markup routes as the server
// does, pushing each write's "markup" event and refusing changes to a locked piece with a 409.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import zlib from "node:zlib";
import { zipSync } from "fflate";
import type { Locator, Page } from "@playwright/test";
import { DUCK_POND, HUNT_UID, type FakeApi } from "./fakeApi";
import { expect, expectOpen, openBoard, openDrawer, png, still, test, toasts } from "./helpers";

const BOARD = 9201, WIDE = 9202, TALL = 9203;
const SHOTS = path.resolve(process.cwd(), "../.superpowers/sdd/2026-12-20-jigsaw-boards/shots");

test.use({ deviceScaleFactor: 2 });

function seed(api: FakeApi) {
  api.media.set(BOARD, png(400, 300, { x: 300, y: 100, s: 4 }, [0xf1, 0xf3, 0xf5]));
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(TALL, png(100, 200, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.puzzleImages.set(DUCK_POND, [BOARD, WIDE, TALL].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
}

const editor = (page: Page) => page.getByRole("dialog").filter({ has: page.locator(`img[src="/api/media/${BOARD}"][draggable=false]`) });
const boardImg = (page: Page) => editor(page).locator(`img[src="/api/media/${BOARD}"][draggable=false]`).first();
// The editor's pieces, not the copies on the strip's board thumbnail behind it.
const pieceEl = (page: Page, id: number) => page.locator(`[data-piece="${id}"]:not([data-board-thumb] *)`);

async function openEditor(page: Page) {
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByTitle("Mark up").first().click();
  const img = boardImg(page);
  await expect.poll(() => img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBe(400);
  await still(img);
}

async function addBoth(page: Page, api: FakeApi, shot = false) {
  await page.getByRole("button", { name: "Add pieces" }).click();
  const picker = page.getByRole("dialog", { name: "Add pieces" });
  await expect(picker.getByRole("checkbox", { name: "Puzzle image 2" })).toBeVisible();
  // The picture being marked up is not offered.
  await expect(picker.getByRole("checkbox", { name: "Puzzle image 1" })).toHaveCount(0);
  await picker.getByRole("checkbox", { name: "Select all" }).check();
  if (shot) await page.screenshot({ path: `${SHOTS}/task7-b-picker.png` });
  await picker.getByRole("button", { name: "Add 2 pieces" }).click();
  await expect.poll(() => api.marksOn(BOARD).length).toBe(2);
  const [a, b] = api.marksOn(BOARD);
  await expect(pieceEl(page, a.id)).toBeVisible();
  await expect(pieceEl(page, b.id)).toBeVisible();
  return [a, b];
}

/** Centre of a piece on screen. */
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

/** A request made after everything the page has already sent, answered: once it is back, a
 *  write the last gesture made (a PATCH on pointer-up) has reached the fake. Without this an
 *  "and nothing was sent" check can run before the request it is meant to catch. */
async function fence(page: Page) {
  await page.evaluate(() => fetch("/api/auth/site").then((r) => r.text()));
}

/** Where a stored centre is on screen, from the board image's box. */
async function screenOf(page: Page, [x, y]: [number, number]) {
  const r = (await boardImg(page).boundingBox())!;
  return { x: r.x + x * r.width, y: r.y + y * r.height };
}

test("add, move, lock, erase over, unlock and remove pieces", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  await page.screenshot({ path: `${SHOTS}/task7-a-toolbar.png`, clip: { x: 0, y: 0, width: 1280, height: 140 } });

  const [a, b] = await addBoth(page, api, true);
  // Each from its source's shape and relative size (wide 2:1 is twice the tall 1:2's width), laid in a grid of equal cells (a 10% gap) in the order picked.
  expect([a.shape.media, b.shape.media]).toEqual([WIDE, TALL]);
  expect([a.shape.ar, b.shape.ar]).toEqual([0.5, 2]);
  expect([a.shape.w, b.shape.w, a.shape.rot, b.shape.rot, a.shape.locked, b.shape.locked]).toEqual([0.25, 0.125, 0, 0, false, false]);
  expect(b.shape.points[0][0] - a.shape.points[0][0]).toBeCloseTo(0.25 * 1.1, 3);
  expect(b.shape.points[0][1]).toBeCloseTo(a.shape.points[0][1], 3);

  // Move: drag the top piece; one PATCH, of its points.
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const before = api.mutations().length;
  await drag(page, await centreOf(pieceEl(page, b.id)), 60, 40);
  await expect.poll(() => api.mutations().length).toBe(before + 1);
  const patch = api.mutations().at(-1)!;
  expect(patch.method).toBe("PATCH");
  expect(Object.keys(patch.body as object)).toEqual(["points"]);
  const moved = api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.points[0];
  expect(moved[0]).toBeGreaterThan(b.shape.points[0][0]);
  expect(moved[1]).toBeGreaterThan(b.shape.points[0][1]);
  await page.screenshot({ path: `${SHOTS}/task7-c-selected.png` });

  // It persists: a fresh page loads it where it was left.
  await page.reload();
  await openEditor(page);
  const at = await screenOf(page, moved);
  const c = await centreOf(pieceEl(page, b.id));
  expect(Math.abs(c.x - at.x)).toBeLessThan(1);
  expect(Math.abs(c.y - at.y)).toBeLessThan(1);

  // Lock it: a badge, no handles; a drag selects it but moves nothing.
  await page.getByRole("button", { name: "Move", exact: true }).click();
  await page.mouse.click(c.x, c.y);
  await editor(page).getByRole("button", { name: "Lock", exact: true }).click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.locked).toBe(true);
  await expect(pieceEl(page, b.id).getByRole("img", { name: "Locked" })).toBeVisible();
  await expect(editor(page).locator("[data-handle]")).toHaveCount(0);
  await expect(editor(page).getByRole("button", { name: "Remove" })).toBeDisabled();
  await editor(page).getByRole("button", { name: "Remove" }).locator("..").hover();
  await expect(page.getByText("Unlock to remove")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/task7-d-locked.png` });
  const n = api.mutations().length;
  await drag(page, c, 80, 50);
  expect(api.mutations().length).toBe(n);
  expect(await centreOf(pieceEl(page, b.id))).toEqual(c);

  // The Eraser sweeps straight over both pieces and takes neither.
  await page.getByRole("button", { name: "Erase", exact: true }).click();
  await page.mouse.move(c.x - 150, c.y);
  await page.mouse.down();
  await page.mouse.move(c.x + 150, c.y, { steps: 12 });
  await page.mouse.up();
  expect(api.mutations().length).toBe(n);
  await expect(pieceEl(page, a.id)).toBeVisible();
  await expect(pieceEl(page, b.id)).toBeVisible();

  // Unlock, then Remove: gone, here and on the server.
  await page.getByRole("button", { name: "Move", exact: true }).click();
  await page.mouse.click(c.x, c.y);
  await editor(page).getByRole("button", { name: "Unlock" }).click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.locked).toBe(false);
  await editor(page).getByRole("button", { name: "Remove" }).click();
  await expect(pieceEl(page, b.id)).toHaveCount(0);
  await expect.poll(() => api.marksOn(BOARD).map((m) => m.id)).toEqual([a.id]);
  expect(api.mutations().at(-1)!.method).toBe("DELETE");
});

test("Space activates a button in the Add pieces picker (the pan swallow stops at the editor)", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  await page.getByRole("button", { name: "Add pieces" }).click();
  const picker = page.getByRole("dialog", { name: "Add pieces" });
  await expect(picker.getByRole("checkbox", { name: "Puzzle image 2" })).toBeVisible();
  await picker.getByRole("button", { name: "Cancel" }).focus();
  await page.keyboard.press("Space");
  await expect(picker).toHaveCount(0);
});

test("a corner resizes and the rotate handle turns; Escape lets go of the piece, not the editor", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  const [, b] = await addBoth(page, api);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const c = await centreOf(pieceEl(page, b.id));
  await page.mouse.click(c.x, c.y);
  const se = (await editor(page).locator("[data-handle=se]").boundingBox())!;
  // Out along the diagonal, to half as far again from the centre: 1.5 times as wide (0.125 to 0.1875).
  const sx = se.x + se.width / 2, sy = se.y + se.height / 2;
  await drag(page, { x: sx, y: sy }, (sx - c.x) / 2, (sy - c.y) / 2);
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.w).toBeCloseTo(0.1875, 2);
  expect(Object.keys(api.mutations().at(-1)!.body as object)).toEqual(["piece"]);

  const rot = (await editor(page).locator("[data-handle=rotate]").boundingBox())!;
  const r = { x: rot.x + rot.width / 2, y: rot.y + rot.height / 2 };
  // From straight above the centre to straight right of it: a quarter turn clockwise.
  await page.mouse.move(r.x, r.y);
  await page.mouse.down();
  await page.mouse.move(c.x + (c.y - r.y), c.y, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.rot).toBeCloseTo(90, 0);

  await page.keyboard.press("Escape");
  await expect(editor(page).getByRole("button", { name: "Lock", exact: true })).toHaveCount(0);
  await expectOpen(page, editor(page), page.getByRole("button", { name: "Add pieces" }));
});

test("the Lock bar keeps clear of the rotate handle, below an upside-down piece and above one low in the view", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  const [a, b] = await addBoth(page, api);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const dot = editor(page).locator("[data-handle=rotate]");
  const lock = editor(page).getByRole("button", { name: "Lock", exact: true });
  /** Whether the bar's row reaches the rotate handle. The bar is centred on the piece, so the
   *  row is enough: the handle is always within its width here. */
  const covered = async () => {
    const r = (await dot.boundingBox())!, l = (await lock.boundingBox())!;
    return r.y < l.y + l.height + 5 && r.y + r.height > l.y - 5;
  };
  // Upside down, as the user had it: the handle points down, at the bar.
  await api.changeMarkFromOutside(BOARD, b.id, (m) => { m.shape.rot = 178; });
  await expect(pieceEl(page, b.id)).toHaveAttribute("style", /rotate\(178deg\)/);
  const c = await centreOf(pieceEl(page, b.id));
  await page.mouse.click(c.x, c.y);
  await expect(lock).toBeVisible();
  expect((await dot.boundingBox())!.y).toBeGreaterThan(c.y);
  expect(await covered()).toBe(false);
  // And it still turns the piece: from below the centre to its right, a quarter turn back.
  const h = await centreOf(dot);
  await drag(page, h, c.x + (h.y - c.y) - h.x, c.y - h.y);
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.rot).toBeCloseTo(90, 0);

  // Upright and panned to the bottom of the view: the bar goes above, where the handle is.
  const frame = pieceEl(page, a.id).locator('xpath=ancestor::div[contains(@style,"touch-action")]').first();
  const f = (await frame.boundingBox())!, p = (await pieceEl(page, a.id).boundingBox())!;
  await page.keyboard.down("Control");
  await drag(page, await centreOf(pieceEl(page, a.id)), 0, f.y + f.height - 20 - (p.y + p.height));
  await page.keyboard.up("Control");
  const low = await centreOf(pieceEl(page, a.id));
  await page.mouse.click(low.x, low.y);
  await expect.poll(async () => (await lock.boundingBox())!.y).toBeLessThan(low.y - p.height / 2);
  expect(await covered()).toBe(false);
});

test("the cursor is grab again on release, while the save is still in flight and the piece stays put", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  const [, b] = await addBoth(page, api);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const frame = pieceEl(page, b.id).locator('xpath=ancestor::div[contains(@style,"touch-action")]').first();
  const cursor = () => frame.evaluate((el) => getComputedStyle(el).cursor);
  const start = await centreOf(pieceEl(page, b.id));
  const held = api.hold("mark_edit");
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(start.x + 30, start.y + 15, { steps: 4 });
  await page.mouse.move(start.x + 60, start.y + 30, { steps: 4 });
  await expect.poll(cursor).toBe("grabbing");
  await page.mouse.up();
  await held.arrived;
  // The PATCH is still unanswered: the cursor has gone back, the piece has not.
  await expect.poll(cursor).toBe("grab");
  const there = await centreOf(pieceEl(page, b.id));
  expect(there.x).toBeGreaterThan(start.x + 50);
  held.release();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.points[0][0])
    .toBeGreaterThan(b.shape.points[0][0]);
  expect(await cursor()).toBe("grab");
});

test("a refused move snaps the piece back with a toast", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  const [, b] = await addBoth(page, api);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const start = await centreOf(pieceEl(page, b.id));
  api.failNext("mark_edit", 409, { error: "That piece is locked." });
  await drag(page, start, 70, 30);
  await expect(toasts(page)).toHaveText("That piece is locked.");
  await expect.poll(() => centreOf(pieceEl(page, b.id))).toEqual(start);
  expect(api.marksOn(BOARD).find((m) => m.id === b.id)!.shape.points).toEqual(b.shape.points);
});

test("undoing a piece someone has since locked is refused once, and that undo is spent", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  const [a, b] = await addBoth(page, api);
  await api.changeMarkFromOutside(BOARD, b.id, (m) => { m.shape.locked = true; });
  await expect(pieceEl(page, b.id).getByRole("img", { name: "Locked" })).toBeVisible();
  await page.keyboard.press("Control+z");
  await expect(toasts(page)).toHaveText("That piece is locked.");
  await expect(pieceEl(page, b.id)).toBeVisible();
  // The next undo takes the piece before it.
  await page.keyboard.press("Control+z");
  await expect(pieceEl(page, a.id)).toHaveCount(0);
  await expect.poll(() => api.marksOn(BOARD).map((m) => m.id)).toEqual([b.id]);
  await expect(toasts(page)).toHaveCount(1);
});

test.describe("a teammate's change arrives mid-drag", () => {
  test("locked: the drag is dropped, the piece goes back, nothing is sent and no toast", async ({ page, api }) => {
    seed(api);
    await openEditor(page);
    const [, b] = await addBoth(page, api);
    await page.getByRole("button", { name: "Move", exact: true }).click();
    const start = await centreOf(pieceEl(page, b.id));
    const sent = api.mutations().length;
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(start.x + 40, start.y + 20, { steps: 4 });
    await expect.poll(async () => (await centreOf(pieceEl(page, b.id))).x).toBeGreaterThan(start.x + 30);
    await api.changeMarkFromOutside(BOARD, b.id, (m) => { m.shape.locked = true; });
    await expect(pieceEl(page, b.id).getByRole("img", { name: "Locked" })).toBeVisible();
    await page.mouse.move(start.x + 80, start.y + 40, { steps: 4 });
    await page.mouse.up();
    await fence(page);
    await expect.poll(() => centreOf(pieceEl(page, b.id))).toEqual(start);
    expect(api.mutations().length).toBe(sent);
    await expect(toasts(page)).toHaveCount(0);
    // Still selected (it is there, just locked): Unlock is offered.
    await expect(editor(page).getByRole("button", { name: "Unlock" })).toBeVisible();
  });

  test("removed: the drag is dropped quietly and the selection cleared", async ({ page, api }) => {
    seed(api);
    await openEditor(page);
    const [a, b] = await addBoth(page, api);
    await page.getByRole("button", { name: "Move", exact: true }).click();
    const start = await centreOf(pieceEl(page, b.id));
    const sent = api.mutations().length;
    await page.mouse.move(start.x, start.y);
    await page.mouse.down();
    await page.mouse.move(start.x + 40, start.y + 20, { steps: 4 });
    await expect(editor(page).getByRole("button", { name: "Lock", exact: true })).toBeVisible();
    await api.removeMarkFromOutside(BOARD, b.id);
    await expect(pieceEl(page, b.id)).toHaveCount(0);
    await page.mouse.move(start.x + 80, start.y + 40, { steps: 4 });
    await page.mouse.up();
    await fence(page);
    expect(api.mutations().length).toBe(sent);
    await expect(toasts(page)).toHaveCount(0);
    await expect(editor(page).getByRole("button", { name: "Lock", exact: true })).toHaveCount(0);
    await expect(pieceEl(page, a.id)).toBeVisible();
  });
});

test("Ctrl-drag pans the board with its pieces and writes nothing", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  const [a, b] = await addBoth(page, api);
  const before = [await centreOf(pieceEl(page, a.id)), await centreOf(pieceEl(page, b.id))];
  const board = await centreOf(boardImg(page));
  const sent = api.mutations().length;
  // Pressed on a piece, with the Move tool out: Ctrl still pans rather than moving it.
  await page.getByRole("button", { name: "Move", exact: true }).click();
  await page.keyboard.down("Control");
  await drag(page, before[1], -90, 50);
  await page.keyboard.up("Control");
  await fence(page);
  const after = [await centreOf(pieceEl(page, a.id)), await centreOf(pieceEl(page, b.id))];
  const boardAfter = await centreOf(boardImg(page));
  for (const [p, q] of [[before[0], after[0]], [before[1], after[1]], [board, boardAfter]]) {
    expect(q.x - p.x).toBeCloseTo(-90, 0);
    expect(q.y - p.y).toBeCloseTo(50, 0);
  }
  expect(api.mutations().length).toBe(sent);
  expect(api.marksOn(BOARD).map((m) => m.shape.points)).toEqual([a.shape.points, b.shape.points]);
});

// ---- New jigsaw -------------------------------------------------------------------------------

test("New jigsaw makes a dark grey board captioned Jigsaw, with the ticked pictures placed on it", async ({ page, api }) => {
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(TALL, png(100, 200, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.puzzleImages.set(DUCK_POND, [WIDE, TALL].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  const button = page.getByRole("button", { name: "New jigsaw" });
  await expect(button).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/task9-a-button.png` });
  await button.click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByRole("radio", { name: "Dark grey" }).click();
  await dialog.getByRole("checkbox", { name: "Select all" }).check();
  await expect(dialog.getByRole("button", { name: "Create with 2 pieces" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/task9-b-dialog.png` });
  await dialog.getByRole("button", { name: "Create with 2 pieces" }).click();

  // The board is the first upload, and it is on the puzzle's strip with its caption.
  const BOARD_NEW = 9900;
  await expect.poll(() => api.marksOn(BOARD_NEW).length).toBe(2);
  expect(api.captions.get(BOARD_NEW)).toBe("Jigsaw");
  expect(api.puzzleImages.get(DUCK_POND)!.map((i) => i.media_id)).toEqual([WIDE, TALL, BOARD_NEW]);
  const sources = api.marksOn(BOARD_NEW).map((m) => (m.shape as { media: number }).media);
  expect(sources).toEqual([WIDE, TALL]);

  // Mark-up opens on the new board with both pieces drawn on it, in the chosen colour.
  const board = page.locator(`img[src="/api/media/${BOARD_NEW}"][draggable=false]`).first();
  await expect(board).toBeVisible();
  await expect.poll(() => board.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth)).toBeGreaterThanOrEqual(2000);
  const px = await board.evaluate((el: HTMLImageElement) => {
    const c = document.createElement("canvas");
    c.width = c.height = 1;
    const ctx = c.getContext("2d")!;
    ctx.drawImage(el, 0, 0);
    return Array.from(ctx.getImageData(0, 0, 1, 1).data);
  });
  expect(px).toEqual([0x3a, 0x3a, 0x3a, 255]);
  for (const m of api.marksOn(BOARD_NEW)) await expect(pieceEl(page, m.id)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/task9-c-opened.png` });
});

test("a piece that fails to save shows an error and the board is still opened", async ({ page, api }) => {
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.puzzleImages.set(DUCK_POND, [{
    id: 900, media_id: WIDE, media_url: `/api/media/${WIDE}`, source_region_id: null, position: 0, caption: null,
  }]);
  api.failNext("mark_create", 500, { error: "boom" });
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByRole("checkbox", { name: "Select all" }).check();
  await dialog.getByRole("button", { name: "Create with 1 piece" }).click();
  await expect(page.locator(`img[src="/api/media/9900"][draggable=false]`).first()).toBeVisible();
  expect(api.marksOn(9900)).toHaveLength(0);
  await expect(toasts(page)).toHaveCount(1);
});

test("one piece failing to save does not drop the others", async ({ page, api }) => {
  const ids = [WIDE, TALL, 9204];
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(TALL, png(100, 200, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.media.set(9204, png(120, 120, { x: 10, y: 10, s: 20 }, [0x69, 0xdb, 0x7c]));
  api.puzzleImages.set(DUCK_POND, ids.map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
  api.failNext("mark_create", 500, { error: "boom" }); // the first piece only
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByRole("checkbox", { name: "Select all" }).check();
  await dialog.getByRole("button", { name: "Create with 3 pieces" }).click();
  await expect.poll(() => api.marksOn(9900).length).toBe(2);
  expect(api.marksOn(9900).map((m) => (m.shape as { media: number }).media)).toEqual([TALL, 9204]);
  await expect(toasts(page)).toHaveText("One piece couldn't be added to the board.");
});

// ---- Overlay loading --------------------------------------------------------------------------

test("the overlay says it is loading the picture, not that nothing was chosen, until it arrives", async ({ page, api }) => {
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.puzzleImages.set(DUCK_POND, [{
    id: 900, media_id: WIDE, media_url: `/api/media/${WIDE}`, source_region_id: null, position: 0, caption: null,
  }]);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "Overlay" }).click();
  const dialog = page.getByRole("dialog", { name: /overlay/i });
  const start = dialog.getByRole("button", { name: "Start" });
  await expect(start).toBeEnabled();
  const held = api.holdMedia(WIDE);
  await start.click();
  await held.arrived;
  await expect(dialog.getByText("Loading the picture…")).toBeVisible();
  await expect(dialog.getByText("Paste, drop or choose an image for the background")).toHaveCount(0);
  held.release();
  await expect(dialog.getByText("Loading the picture…")).toHaveCount(0);
  await expect(dialog.getByText("Paste, drop or choose an image for the background")).toHaveCount(0);
  await expect(dialog.getByText("Puzzle image 1")).toBeVisible(); // the background is in the layer list
});

// ---- Strip thumbnail --------------------------------------------------------------------------

test("after New jigsaw the strip's board thumbnail shows the board with its pieces on it", async ({ page, api }) => {
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(TALL, png(100, 200, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.puzzleImages.set(DUCK_POND, [WIDE, TALL].map((media_id, i) => ({
    id: 900 + i, media_id, media_url: `/api/media/${media_id}`, source_region_id: null, position: i, caption: null,
  })));
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByRole("checkbox", { name: "Select all" }).check();
  await dialog.getByRole("button", { name: "Create with 2 pieces" }).click();
  await expect.poll(() => api.marksOn(9900).length).toBe(2);
  await expect(page.locator(`img[src="/api/media/9900"][draggable=false]`).first()).toBeVisible();
  // Close the editor: the strip is behind it.
  await page.keyboard.press("Escape");
  const thumb = page.locator("[data-board-thumb]");
  await expect(thumb).toHaveCount(1);
  await expect(thumb.locator('img[src="/api/media/9900"]')).toHaveCount(1);
  await expect(thumb.locator('[data-piece] img')).toHaveCount(2);
  const sources = await thumb.locator('[data-piece] img').evaluateAll((els) => els.map((e) => e.getAttribute("src")));
  expect(sources).toEqual([`/api/media/${WIDE}`, `/api/media/${TALL}`]);
  // The plain pictures stay plain.
  await expect(page.getByTitle("Mark up")).toHaveCount(3);
});

test("an evidence picture with pieces on it shows its board in the strip; one without stays plain", async ({ page, api }) => {
  api.media.set(WIDE, png(200, 100, { x: 10, y: 10, s: 20 }, [0x74, 0xc0, 0xfc]));
  api.media.set(7001, png(100, 100, { x: 10, y: 10, s: 4 }, [0xf1, 0xf3, 0xf5]));
  api.marks.set(7001, [{
    id: 5001, media_id: 7001, kind: "piece", text: null, style: {},
    shape: { points: [[0.5, 0.5]], media: WIDE, w: 0.4, ar: 2, rot: 0, locked: false },
  }]);
  await openBoard(page);
  await openDrawer(page, "Cotton Candy Colours");
  const thumb = page.locator("[data-board-thumb]");
  await expect(thumb).toHaveCount(1);
  await expect(thumb.locator('[data-piece] img')).toHaveCount(1);
  await expect(thumb.locator('[data-piece] img')).toHaveAttribute("src", `/api/media/${WIDE}`);
});

// ---- Pieces from the computer -----------------------------------------------------------------

const pieceWidth = (api: FakeApi, mark: { shape: unknown }) => api.media.get((mark.shape as { media: number }).media)!.readUInt32BE(16);
const upload = (name: string, data: Buffer) => ({ name, mimeType: name.endsWith(".png") ? "image/png" : "text/plain", buffer: data });
const piecePng = (w: number) => png(w, 80, { x: 4, y: 4, s: 8 }, [0x74, 0xc0, 0xfc]);

test("New jigsaw from a zip: the pictures are pieces in filename order, a text file is skipped silently, none join the strip", async ({ page, api }) => {
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  const zip = Buffer.from(zipSync({
    "set/piece10.png": piecePng(300), "set/piece2.png": piecePng(200), "set/piece1.png": piecePng(100),
    "set/notes.txt": Buffer.from("hello"), "__MACOSX/set/._piece1.png": Buffer.from("junk"),
  }));
  await dialog.getByLabel("Piece zip", { exact: true }).setInputFiles(upload("pieces.zip", zip));
  await expect(dialog.getByText(/^piece\d+\.png$/)).toHaveText(["piece1.png", "piece2.png", "piece10.png"]);
  await dialog.getByRole("button", { name: "Create with 3 pieces" }).click();

  // Three pieces then the board (9903); the pieces are in natural order and not on the puzzle.
  await expect.poll(() => api.marksOn(9903).length).toBe(3);
  expect(api.marksOn(9903).map((m) => pieceWidth(api, m))).toEqual([100, 200, 300]);
  expect(api.puzzleImages.get(DUCK_POND)!.map((i) => i.media_id)).toEqual([9903]);
  await expect(page.locator(`img[src="/api/media/9903"][draggable=false]`).first()).toBeVisible();
  await expect(toasts(page)).toHaveCount(0);
});

test("a folder chosen on the computer lists its pictures in natural order of their paths, skipping the rest", async ({ page, api }) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "pieces-"));
  fs.mkdirSync(path.join(dir, "sub"));
  fs.writeFileSync(path.join(dir, "piece2.png"), piecePng(200));
  fs.writeFileSync(path.join(dir, "piece10.png"), piecePng(300));
  fs.writeFileSync(path.join(dir, "sub", "a.png"), piecePng(100));
  fs.writeFileSync(path.join(dir, "readme.txt"), "x");
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByLabel("Piece folder", { exact: true }).setInputFiles(dir);
  await expect(dialog.getByText(/^(piece\d+|a)\.png$/)).toHaveText(["piece2.png", "piece10.png", "a.png"]);
  // Not created here: Chromium sends a directory input's files from disk, which Playwright's
  // route cannot read back (the fake sees an empty body), so the upload of a folder's files is
  // covered by the same code path in the files and zip tests; this one covers the folder reading.
  await expect(dialog.getByRole("button", { name: "Create with 3 pieces" })).toBeEnabled();
  expect(api.requests.some((r) => r.method === "POST")).toBe(false);
});

test("Add pieces from two chosen files places them on the board and not on the puzzle", async ({ page, api }) => {
  seed(api);
  await openEditor(page);
  await page.getByRole("button", { name: "Add pieces" }).click();
  const picker = page.getByRole("dialog", { name: "Add pieces" });
  await picker.getByLabel("Piece files", { exact: true }).setInputFiles([upload("b.png", piecePng(200)), upload("a.png", piecePng(100))]);
  await picker.getByRole("button", { name: "Add 2 pieces" }).click();
  await expect.poll(() => api.marksOn(BOARD).length).toBe(2);
  expect(api.marksOn(BOARD).map((m) => pieceWidth(api, m))).toEqual([100, 200]); // natural order, not the order picked
  expect(api.puzzleImages.get(DUCK_POND)!.map((i) => i.media_id)).toEqual([BOARD, WIDE, TALL]);
  await expect(picker).toBeHidden();
  for (const m of api.marksOn(BOARD)) await expect(pieceEl(page, m.id)).toBeVisible();
});

test("a file over the upload limit is named once, and the rest are still added", async ({ page, api }) => {
  const small = piecePng(100), big = png(1500, 1500, { x: 4, y: 4, s: 8 }, [0x10, 0x20, 0x30]);
  api.uploadMaxBytes = Math.round((small.length + big.length) / 2);
  expect(big.length).toBeGreaterThan(small.length);
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByLabel("Piece files", { exact: true }).setInputFiles([upload("small.png", small), upload("huge.png", big)]);
  await dialog.getByRole("button", { name: "Create with 2 pieces" }).click();
  await expect.poll(() => api.marksOn(9901).length).toBe(1);
  await expect(toasts(page)).toHaveCount(1);
  await expect(toasts(page)).toContainText("huge.png");
  expect(api.requests.filter((r) => r.method === "POST" && r.path === `/api/hunts/${HUNT_UID}/media`)).toHaveLength(2);
});

test("the dialog cannot be closed while pieces upload", async ({ page, api }) => {
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByLabel("Piece files", { exact: true }).setInputFiles([upload("a.png", piecePng(100)), upload("b.png", piecePng(120))]);
  const release = api.hold("media_upload");
  await dialog.getByRole("button", { name: "Create with 2 pieces" }).click();
  await release.arrived;
  await expect(dialog.getByRole("status")).toContainText("Uploading");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();
  release.release();
  await expect.poll(() => api.marksOn(9902).length).toBe(2);
});

// ---- Clicks go through a piece's see-through parts ---------------------------------------------

/** A w x h RGBA PNG, solid blue except the top-left quadrant, which is fully transparent. */
function pngClearTopLeft(w: number, h: number): Buffer {
  const raw = Buffer.alloc((w * 4 + 1) * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * (w * 4 + 1) + 1 + x * 4;
      const clear = x < w / 2 && y < h / 2;
      raw.set(clear ? [0, 0, 0, 0] : [0x22, 0x66, 0xdd, 0xff], i);
    }
  }
  const chunk = (type: string, data: Buffer) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(zlib.crc32(td));
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr.set([8, 6, 0, 0, 0], 8);
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}

test("a click on an upper piece's transparent part selects the piece beneath; on its solid part, the upper", async ({ page, api }) => {
  seed(api);
  const LOWER = 9301, UPPER = 9302;
  api.media.set(LOWER, png(100, 100, { x: 10, y: 10, s: 20 }, [0xff, 0xd4, 0x3b]));
  api.media.set(UPPER, pngClearTopLeft(100, 100));
  const mk = (id: number, media: number) => ({
    id, media_id: BOARD, kind: "piece" as const, text: null, style: {},
    shape: { points: [[0.5, 0.5]] as [number, number][], media, w: 0.4, ar: 1, rot: 0, locked: false },
  });
  api.marks.set(BOARD, [mk(7001, LOWER), mk(7002, UPPER)]);
  await openEditor(page);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const lower = pieceEl(page, 7001), upper = pieceEl(page, 7002);
  // Both pieces' alpha samples are ready: no sleep, the page says so.
  await expect(lower).toHaveAttribute("data-alpha-ready", "true");
  await expect(upper).toHaveAttribute("data-alpha-ready", "true");
  const box = (await upper.boundingBox())!;

  // The upper's transparent top-left quadrant: the lower piece is what is selected.
  await page.mouse.click(box.x + box.width * 0.25, box.y + box.height * 0.25);
  await expect(lower).toHaveAttribute("data-selected", "true");
  await expect(upper).not.toHaveAttribute("data-selected", "true");

  // Its opaque bottom-right quadrant: the upper. (The lower's handles are outside this point.)
  await page.mouse.click(box.x + box.width * 0.75, box.y + box.height * 0.75);
  await expect(upper).toHaveAttribute("data-selected", "true");
  await expect(lower).not.toHaveAttribute("data-selected", "true");
});

// ---- Stacking: Forward / Backward / To front / To back -----------------------------------------

/** Is piece `a` drawn after (above) piece `b` in the editor? */
const drawnAbove = (page: Page, a: number, b: number) => page.evaluate(([x, y]) => {
  const q = (id: number) => document.querySelector(`[data-piece="${id}"]:not([data-board-thumb] *)`)!;
  return !!(q(y).compareDocumentPosition(q(x)) & Node.DOCUMENT_POSITION_FOLLOWING);
}, [a, b]);

test("Forward puts an overlapping piece on top, the click target follows, and a teammate's change arrives live", async ({ page, api }) => {
  seed(api);
  const mk = (id: number, x: number, media: number, over: Record<string, unknown> = {}) => ({
    id, media_id: BOARD, kind: "piece" as const, text: null, style: {},
    shape: { points: [[x, 0.5]] as [number, number][], media, w: 0.3, ar: 1, rot: 0, locked: false, ...over },
  });
  // 7001 and 7002 overlap; 7003 is far away on the right, above both.
  api.marks.set(BOARD, [mk(7001, 0.3, WIDE, { z: 0 }), mk(7002, 0.4, TALL, { z: 1 }), mk(7003, 0.85, WIDE, { w: 0.1, z: 2 })]);
  await openEditor(page);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  expect(await drawnAbove(page, 7002, 7001)).toBe(true);

  // Select the lower piece by its exposed left part. Backward is off (nothing under it
  // overlaps), Forward is on.
  const box = (await pieceEl(page, 7001).boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.1, box.y + box.height / 2);
  await expect(pieceEl(page, 7001)).toHaveAttribute("data-selected", "true");
  await expect(page.locator('[data-stack="backward"]')).toBeDisabled();
  await expect(page.locator('[data-stack="forward"]')).toBeEnabled();

  const before = api.mutations().length;
  await page.locator('[data-stack="forward"]').click();
  await expect.poll(() => api.mutations().length).toBe(before + 1);
  const patch = api.mutations().at(-1)!;
  expect(patch.method).toBe("PATCH");
  expect(patch.body).toEqual({ piece: { z: 1.5 } });
  expect(api.marksOn(BOARD).find((m) => m.id === 7001)!.shape.z).toBe(1.5);

  // Drawn after the other, and the overlap now picks it.
  await expect.poll(() => drawnAbove(page, 7001, 7002)).toBe(true);
  const o = (await pieceEl(page, 7002).boundingBox())!, l = (await pieceEl(page, 7001).boundingBox())!;
  const mid = { x: (Math.max(o.x, l.x) + Math.min(o.x + o.width, l.x + l.width)) / 2, y: l.y + l.height / 2 };
  await page.keyboard.press("Escape");
  await page.mouse.click(mid.x, mid.y);
  await expect(pieceEl(page, 7001)).toHaveAttribute("data-selected", "true");

  // A teammate's change (the fake pushes it as the server does) reorders this editor live.
  await api.changeMarkFromOutside(BOARD, 7002, (m) => { m.shape.z = 5; });
  await expect.poll(() => drawnAbove(page, 7002, 7001)).toBe(true);

  // To front: past even the piece that overlaps nothing.
  await page.locator('[data-stack="front"]').click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === 7001)!.shape.z).toBe(6);
  await expect(page.locator('[data-stack="front"]')).toBeDisabled();
});

test("a locked piece's stacking buttons are disabled with a tooltip; other pieces can still go past it", async ({ page, api }) => {
  seed(api);
  const mk = (id: number, x: number, media: number, locked: boolean) => ({
    id, media_id: BOARD, kind: "piece" as const, text: null, style: {},
    shape: { points: [[x, 0.5]] as [number, number][], media, w: 0.3, ar: 1, rot: 0, locked },
  });
  api.marks.set(BOARD, [mk(7001, 0.3, WIDE, true), mk(7002, 0.4, TALL, false)]);
  await openEditor(page);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const box = (await pieceEl(page, 7001).boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.1, box.y + box.height / 2);
  await expect(pieceEl(page, 7001)).toHaveAttribute("data-selected", "true");
  for (const k of ["forward", "backward", "front", "back"]) await expect(page.locator(`[data-stack="${k}"]`)).toBeDisabled();
  await page.locator('[data-stack="front"]').locator("xpath=..").hover();
  await expect(page.getByRole("tooltip", { name: "Unlock to move it" })).toBeVisible();

  // The unlocked piece above it can go below the locked one.
  await page.mouse.click(box.x + box.width * 0.95, box.y + box.height / 2);
  await expect(pieceEl(page, 7002)).toHaveAttribute("data-selected", "true");
  await page.locator('[data-stack="backward"]').click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === 7002)!.shape.z).toBe(-1);
  expect(api.marksOn(BOARD).find((m) => m.id === 7001)!.shape.z).toBeUndefined();
  await expect.poll(() => drawnAbove(page, 7001, 7002)).toBe(true);
});

test("on a board made before stacking (no z anywhere), Forward moves a piece exactly one place", async ({ page, api }) => {
  seed(api);
  const mk = (id: number, x: number) => ({
    id, media_id: BOARD, kind: "piece" as const, text: null, style: {},
    shape: { points: [[x, 0.5]] as [number, number][], media: WIDE, w: 0.3, ar: 1, rot: 0, locked: false },
  });
  api.marks.set(BOARD, [mk(7001, 0.3), mk(7002, 0.35), mk(7003, 0.4), mk(7004, 0.45)]);
  await openEditor(page);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const box = (await pieceEl(page, 7001).boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.05, box.y + box.height / 2);
  await expect(pieceEl(page, 7001)).toHaveAttribute("data-selected", "true");
  await page.locator('[data-stack="forward"]').click();
  await expect.poll(() => api.marksOn(BOARD).find((m) => m.id === 7001)!.shape.z).not.toBeUndefined();
  // Above 7002 only: below 7003 and 7004, which it also overlaps.
  await expect.poll(() => drawnAbove(page, 7001, 7002)).toBe(true);
  expect(await drawnAbove(page, 7003, 7001)).toBe(true);
  expect(await drawnAbove(page, 7004, 7001)).toBe(true);
  expect(await drawnAbove(page, 7003, 7002)).toBe(true);
});

test("New jigsaw with \"Same width for all\" gives pieces of different widths one width", async ({ page, api }) => {
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  await page.getByRole("button", { name: "New jigsaw" }).click();
  const dialog = page.getByRole("dialog", { name: "New jigsaw" });
  await dialog.getByLabel("Piece files", { exact: true }).setInputFiles([upload("a.png", piecePng(100)), upload("b.png", piecePng(300))]);
  await dialog.getByText("Same width for all", { exact: true }).click();
  await dialog.getByRole("button", { name: "Create with 2 pieces" }).click();
  await expect.poll(() => api.marksOn(9902).length).toBe(2);
  const ws = api.marksOn(9902).map((m) => (m.shape as { w: number }).w);
  expect(ws[0]).toBeGreaterThan(0);
  expect(ws[0]).toBe(ws[1]);
  // The widest picture's width (300 px) on the smallest board (2000 px wide), not the narrowest's (100 px: 0.05).
  expect(ws[0]).toBeCloseTo(300 / 2000, 3);
});

test("Add pieces on a board that already has pieces keeps the board's scale", async ({ page, api }) => {
  seed(api);
  // WIDE is 200 px wide and sits at w 0.3: 0.3 of the board per 200 px. TALL is 100 px wide, so it comes
  // in at 0.15 whatever the board's px size, not fitted to the view.
  api.marks.set(BOARD, [{
    id: 7101, media_id: BOARD, kind: "piece" as const, text: null, style: {},
    shape: { points: [[0.5, 0.5]] as [number, number][], media: WIDE, w: 0.3, ar: 0.5, rot: 0, locked: false },
  }]);
  await openEditor(page);
  await page.getByRole("button", { name: "Add pieces" }).click();
  const picker = page.getByRole("dialog", { name: "Add pieces" });
  await picker.getByRole("checkbox", { name: "Puzzle image 3" }).check();
  await picker.getByRole("button", { name: "Add 1 piece" }).click();
  await expect.poll(() => api.marksOn(BOARD).length).toBe(2);
  const added = api.marksOn(BOARD).find((m) => m.id !== 7101)!;
  expect(added.shape.media).toBe(TALL);
  expect(added.shape.w).toBeCloseTo(0.15, 3);
});

test("a stacking step whose saves are refused shows one toast for the lot", async ({ page, api }) => {
  seed(api);
  const mk = (id: number, x: number) => ({
    id, media_id: BOARD, kind: "piece" as const, text: null, style: {},
    shape: { points: [[x, 0.5]] as [number, number][], media: WIDE, w: 0.3, ar: 1, rot: 0, locked: false },
  });
  // Tied (no z): Forward renumbers the pieces, several saves in one step.
  api.marks.set(BOARD, [mk(7001, 0.3), mk(7002, 0.35), mk(7003, 0.4), mk(7004, 0.45)]);
  await openEditor(page);
  await page.getByRole("button", { name: "Move", exact: true }).click();
  const box = (await pieceEl(page, 7001).boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.05, box.y + box.height / 2);
  await expect(pieceEl(page, 7001)).toHaveAttribute("data-selected", "true");
  api.failNext("mark_edit", 409, { error: "That piece is locked." });
  api.failNext("mark_edit", 409, { error: "That piece is locked." });
  await page.locator('[data-stack="forward"]').click();
  await expect(toasts(page)).toHaveCount(1);
  await expect(toasts(page)).toContainText("Couldn't restack 2 pieces");
});
