// L. The hunt list's cards. The fake has two running hunts (Midnight Carnival Hunt, 10 of
// 21 solved, with an end set; Teapot Trials, team "Team Kettle", 3 of 8, no end) and two
// old ones (Harbour Lights Hunt, 34 of 36), all on the server "Quarantine Decrypters".
import type { Page } from "@playwright/test";
import { ORIGIN } from "./fakeApi";
import { expect, test } from "./helpers";

const card = (page: Page, name: string) => page.locator("a.mantine-Card-root", { hasText: name });

async function openList(page: Page) {
  await page.goto(`${ORIGIN}/`);
  await expect(card(page, "Midnight Carnival Hunt")).toBeVisible();
}

test.describe("L. hunt list", () => {
  test("a running hunt's card shows its count with a bar, and what comes next", async ({ page }) => {
    await openList(page);
    const midnight = card(page, "Midnight Carnival Hunt");
    await expect(midnight.getByText("10/21 solved", { exact: true })).toBeVisible();
    await expect(midnight.getByRole("progressbar")).toHaveAttribute("aria-valuenow", /^47\./);
    await expect(midnight.getByText(/^(Ends|Ended) /)).toBeVisible();

    const teapot = card(page, "Teapot Trials");
    await expect(teapot.getByText("3/8 solved", { exact: true })).toBeVisible();
    await expect(teapot.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "37.5");
    await expect(teapot.getByText("Team Kettle", { exact: true })).toBeVisible();
    // No end is set on it, so it has no line about when.
    await expect(teapot.getByText(/^(Starts|Ends|Ended) /)).toHaveCount(0);
  });

  test("the server's name heads the section and is not repeated on the cards", async ({ page }) => {
    await openList(page);
    await expect(page.getByRole("button", { name: /Quarantine Decrypters/ }).first()).toBeVisible();
    await expect(card(page, "Midnight Carnival Hunt")).not.toContainText("Quarantine Decrypters");
    await expect(card(page, "Teapot Trials")).not.toContainText("Quarantine Decrypters");
  });

  test("an old hunt's card shows its count and month, with no bar and no Archived label", async ({ page }) => {
    await openList(page);
    await page.getByRole("button", { name: /Quarantine Decrypters/ }).last().click();
    const harbour = card(page, "Harbour Lights Hunt");
    await expect(harbour.getByText("34/36 solved", { exact: true })).toBeVisible();
    await expect(harbour.getByText(/^[A-Z][a-z]+ \d{4}$/)).toBeVisible();
    await expect(harbour.getByRole("progressbar")).toHaveCount(0);
    await expect(harbour).not.toContainText(/archived/i);
    // Running is light blue; old is not.
    const blue = await card(page, "Midnight Carnival Hunt").evaluate((n) => getComputedStyle(n).backgroundColor);
    await expect(card(page, "Teapot Trials")).toHaveCSS("background-color", blue);
    await expect(harbour).not.toHaveCSS("background-color", blue);
  });
});
