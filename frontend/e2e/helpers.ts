// The test fixture (a fresh fake API per test, attached to the page) and the locators the
// given-answers tests share. Locators go by role, label and text, as a person would.
import zlib from "node:zlib";
import { test as base, expect, type Locator, type Page } from "@playwright/test";
import { FakeApi, HUNT_UID, ORIGIN } from "./fakeApi";

export { expect };

export const test = base.extend<{ api: FakeApi }>({
  // Automatic: every test serves the SPA from it, whether or not it names `api`.
  api: [async ({ page }, use) => {
    const api = new FakeApi();
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await api.attach(page);
    await use(api);
    expect(api.unmocked, "unmocked /api calls").toEqual([]);
    expect(errors, "uncaught page errors").toEqual([]);
  }, { auto: true }],
});

/** The board, opened on By group: as it opens for someone who last used that view here. */
export async function openByGroup(page: Page) {
  await page.addInitScript((k) => localStorage.setItem(k, "board"), `puzzbot.boardView.${HUNT_UID}`);
  await openBoard(page);
}

/** The puzzle-board page, loaded: on All puzzles, the view a hunt first opens on. */
export async function openBoard(page: Page) {
  await page.goto(`${ORIGIN}/hunts/${HUNT_UID}`);
  await expect(page.getByText("Midnight Carnival Hunt").first()).toBeVisible();
}

/** Open a puzzle's drawer from its board row's Notes button. */
export async function openDrawer(page: Page, name: string) {
  await page.locator("tr", { hasText: name }).first().getByLabel("Notes").click();
  await expect(page.getByRole("dialog").filter({ hasText: name }).first()).toBeVisible();
}

export const matchingDialog = (page: Page) => page.getByRole("dialog", { name: /^Matching: / });

/** Board, then Fortune Teller's Cards' drawer, then Sort onto minis. */
export async function openPanel(page: Page) {
  await openBoard(page);
  await openDrawer(page, "Fortune Teller's Cards");
  await page.getByRole("button", { name: "Sort onto minis" }).click();
  await expect(matchingDialog(page)).toBeVisible();
  await expect(page.getByTestId("given-matching-panel")).toBeVisible();
}

const answersTable = (page: Page) => page.getByTestId("given-answers-table");
const minisTable = (page: Page) => page.getByTestId("given-minis-table");

/** An answer's row (role=button, with aria-pressed), by its exact text. */
export const answerRow = (page: Page, answer: string): Locator =>
  answersTable(page).getByRole("button").filter({ has: page.getByText(answer, { exact: true }) });
/** A mini's row, by its exact name. */
export const miniRow = (page: Page, name: string): Locator =>
  minisTable(page).getByRole("button").filter({ has: page.getByText(name, { exact: true }) });
/** A row's cells, as text. */
export const cells = (row: Locator) => row.getByRole("cell");
export const menuButton = (page: Page, answer: string) => page.getByRole("button", { name: `Actions for ${answer}`, exact: true });
export const hint = (page: Page) => page.getByTestId("given-matching-panel").getByText(/^(Tap an answer|Now tap a mini|Filling .*: tap)/);
export const badge = (page: Page, label: "Still needed" | "Unplaced") =>
  page.getByTestId("given-matching-panel").getByText(new RegExp(`^${label} \\d+$`));
export async function setFilter(page: Page, label: "Unplaced" | "All" | "Feeds nothing") {
  await page.getByTestId("given-matching-panel").getByText(label, { exact: true }).first().click();
}
/** Every pressed row in the panel. */
export const pressed = (page: Page) => page.getByTestId("given-matching-panel").locator("[aria-pressed=true]");

/** The On cell (third) of an answer's row. */
export const onCell = (page: Page, answer: string) => cells(answerRow(page, answer)).nth(2);
/** A mini row's Assigned / Expect / Need cell. */
export const miniCell = (page: Page, name: string, col: "assigned" | "expect" | "need") =>
  cells(miniRow(page, name)).nth({ assigned: 2, expect: 3, need: 4 }[col]);

/** The toasts on screen. */
export const toasts = (page: Page) => page.getByRole("alert");

/** Let the page finish what the last event started (React's passive effects, which is where the
 *  dialog learns whether the panel still holds something): two animation frames. Not a sleep:
 *  it waits for the page's own frames.
 *  OBSERVED: two Escapes sent in the same frame act as one (the second arrives before the
 *  dialog's Escape setting is updated); from 16 ms apart they act as two. */
export async function settle(page: Page) {
  await page.evaluate(() => new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
}
/** Press Escape once the page has settled from the previous step. */
export async function escape(page: Page) {
  await settle(page);
  await page.keyboard.press("Escape");
}

/** Wait until nothing on the page is animating: two frames (so a transition that the last event
 *  started has begun), then every running animation or CSS transition with a finite end finished,
 *  then two more frames (Mantine unmounts a closed Modal/Drawer when its exit transition ends).
 *  An infinite animation (a spinner, `iterations: Infinity`) is skipped: its `finished` never
 *  resolves and would hang the wait. */
export async function quiet(page: Page) {
  await settle(page);
  await page.evaluate(() => Promise.all(document.getAnimations()
    .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity)
    .map((a) => a.finished.catch(() => undefined))));
  await settle(page);
}

/** *dialog* is still open, not merely still on screen while it fades out: checked once every
 *  transition has finished (a Mantine Modal or Drawer stays mounted, and "visible" to Playwright,
 *  through its exit transition), at full opacity, and *control* inside it can take a click. */
export async function expectOpen(page: Page, dialog: Locator, control: Locator) {
  await quiet(page);
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveCSS("opacity", "1");
  await control.click({ trial: true, timeout: 2000 });
}

/** *dialog* has closed (unmounted once its exit transition is over). */
export async function expectClosed(page: Page, dialog: Locator) {
  await quiet(page);
  await expect(dialog).toHaveCount(0);
}

/** The matching dialog is open and usable (its Find box takes a click). */
export const expectPanelOpen = (page: Page) =>
  expectOpen(page, matchingDialog(page), page.getByRole("textbox", { name: "Find a given answer" }));
/** The puzzle's drawer is open and usable (its Sort onto minis button takes a click). */
export const expectDrawerOpen = (page: Page, name = "Fortune Teller's Cards") =>
  expectOpen(page, page.getByRole("dialog", { name, exact: true }), page.getByRole("button", { name: "Sort onto minis" }));

// ---- a puzzle with one test picture, for the editor tests ----
// White, 400x300, with one red 4x4 square at (300,100)-(304,104): the overlay editor draws
// to canvases, so the square is how the test finds a picture point on screen there. A PNG,
// not an SVG: the overlay decodes with createImageBitmap, which refuses SVG.
export function png(w: number, h: number, red: { x: number; y: number; s: number },
  bg: [number, number, number] = [0xff, 0xff, 0xff]): Buffer {
  const raw = Buffer.alloc((w * 3 + 1) * h, 0xff);
  for (let y = 0; y < h; y++) {
    raw[y * (w * 3 + 1)] = 0; // filter: none
    if (bg.some((c) => c !== 0xff)) for (let x = 0; x < w; x++) raw.set(bg, y * (w * 3 + 1) + 1 + x * 3);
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
export const PNG = png(400, 300, { x: 300, y: 100, s: 4 });
export const MEDIA_ID = 9101;
export const PUZZLE = "Duck Pond";

export async function withImage(page: Page) {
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

/** Until the element stops moving: the modal's opening transition slides it, and a box
 *  read mid-slide would be measured against a different layout from the zoom's. */
export async function still(el: Locator) {
  // The fullScreen modal slides in (fade-down, translateY(-30px) -> 0) after a few still
  // frames, which the stability check below would pass: wait for the slide to end first.
  await expect.poll(() => el.evaluate((e) => {
    const m = e.closest(".mantine-Modal-content");
    return m ? getComputedStyle(m).transform : "none";
  })).toMatch(/^(none|matrix\(1, 0, 0, 1, 0, 0\))$/);
  await expect.poll(() => el.evaluate((e) => new Promise<boolean>((done) => {
    const a = e.getBoundingClientRect();
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const b = e.getBoundingClientRect();
      done(a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height);
    }));
  }))).toBe(true);
}

