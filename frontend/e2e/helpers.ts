// The test fixture (a fresh fake API per test, attached to the page) and the locators the
// given-answers tests share. Locators go by role, label and text, as a person would.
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

/** The puzzle-board page, loaded. */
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
