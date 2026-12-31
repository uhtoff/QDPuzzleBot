// Convert to feeder: the group ends and its general chat goes with it, so the dialog says so,
// and says so again when people have posted there. The Midway is group 11, its target 101.
import type { Page } from "@playwright/test";
import { expect, openBoard, still, test, toasts } from "./helpers";

const POSTED = /^People have posted in the group's general chat/;

async function openConvert(page: Page) {
  await openBoard(page);
  await page.getByText("Arrange", { exact: true }).first().click();
  await page.getByLabel("Group actions").first().click();
  await page.getByRole("menuitem", { name: "Convert to feeder (keep puzzle)…" }).click();
  const dialog = page.getByRole("dialog", { name: 'Convert "The Midway" to a feeder' });
  await still(dialog);
  return dialog;
}

test.describe("convert to feeder", () => {
  test("says when people have posted in the general chat, and converts", async ({ page, api }) => {
    api.convert.chat_used = true;
    const dialog = await openConvert(page);
    await expect(dialog.getByText(POSTED)).toBeVisible();
    await dialog.getByRole("textbox").fill("The Midway");
    await dialog.getByRole("button", { name: "Convert to feeder" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(toasts(page).filter({ hasText: 'Converted "The Midway" to a feeder' })).toBeVisible();
    expect(api.mutations()).toEqual([
      { method: "POST", path: "/api/puzzles/101/convert-to-feeder", body: null }]);
  });

  test("a chat nobody has posted in is not said to be used", async ({ page }) => {
    const dialog = await openConvert(page);
    await expect(dialog.getByText(/^No feeders are tagged/)).toBeVisible();
    await expect(dialog.getByText(/general chat, if it has one, is deleted/)).toBeVisible();
    await expect(dialog.getByText(POSTED)).toHaveCount(0);
  });

  test("the dialog is open, and usable, while the check is still running", async ({ page, api }) => {
    const held = api.hold("convert_preview");
    const dialog = await openConvert(page);
    await held.arrived;
    await expect(dialog.getByText("Checking what else this would change…")).toBeVisible();
    await dialog.getByRole("textbox").fill("The Midway");
    await expect(dialog.getByRole("button", { name: "Convert to feeder" })).toBeEnabled();
    held.release();
    await expect(dialog.getByText(/^No feeders are tagged/)).toBeVisible();
  });

  test("a check that fails claims nothing", async ({ page, api }) => {
    api.failNext("convert_preview");
    api.failNext("convert_preview");          // asked once more before it gives up
    const dialog = await openConvert(page);
    await expect(dialog.getByText(/^Couldn't check which feeders would be orphaned/)).toBeVisible();
    await expect(dialog.getByText(/^No feeders are tagged/)).toHaveCount(0);
  });
});
