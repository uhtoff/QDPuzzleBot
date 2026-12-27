// H. The board's header: the one-line hunt info under the hunt's name, and the one-row
// filter bar. The fake hunt has a website, a Drive folder, one working sheet ("Hunt-wide
// scratch pad") and a shared login (quarantine-team / carousel-42).
import { expect, openBoard, openByGroup, test } from "./helpers";

test.describe("H. board header", () => {
  test("the hunt's working sheets open from their button, with the box to add one", async ({ page }) => {
    await openBoard(page);
    await expect(page.getByText("Hunt-wide scratch pad")).toHaveCount(0);
    await page.getByRole("button", { name: "Hunt working sheets (1)" }).click();
    await expect(page.getByRole("link", { name: "Hunt-wide scratch pad" })).toBeVisible();
    await expect(page.getByPlaceholder("New hunt sheet name (optional)")).toBeVisible();
    // The focus moves into the list a moment after it opens; Escape closes it from there.
    await expect(page.getByRole("link", { name: "Hunt-wide scratch pad" })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(page.getByText("Hunt-wide scratch pad")).toHaveCount(0);
  });

  test("the password is hidden until Show password, and hidden again after", async ({ page }) => {
    await openBoard(page);
    await expect(page.getByText("quarantine-team", { exact: true })).toBeVisible();
    await expect(page.getByText("carousel-42")).toHaveCount(0);
    await page.getByRole("button", { name: "Show password" }).click();
    await expect(page.getByText("carousel-42", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Hide password" }).click();
    await expect(page.getByText("carousel-42")).toHaveCount(0);
  });

  test("Reset filters and Reset sort are offered only while there is something to reset", async ({ page }) => {
    await openByGroup(page);
    const resetFilters = page.getByRole("button", { name: "Reset filters" });
    const resetSort = page.getByRole("button", { name: "Reset sort" });
    await expect(resetFilters).toHaveCount(0);
    await expect(resetSort).toHaveCount(0);

    await page.getByText("Hide solved", { exact: true }).click();
    await expect(resetFilters).toBeVisible();
    await resetFilters.click();
    await expect(resetFilters).toHaveCount(0);
    await expect(page.getByLabel("Hide solved")).not.toBeChecked();

    await page.getByLabel("Sort by").first().click();
    await page.getByRole("option", { name: "Status", exact: true }).click();
    await expect(resetSort).toBeVisible();
    await expect(page.getByRole("button", { name: "Sort descending" })).toBeVisible();
    await resetSort.click();
    await expect(resetSort).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^Sort (ascending|descending)$/ })).toHaveCount(0);
  });

  test("a laptop keeps the bar, the voice badge, both New buttons and the filters in view", async ({ page }) => {
    await openByGroup(page);
    await expect(page.getByRole("progressbar")).toBeVisible();
    await expect(page.getByLabel("Join hunt voice")).toBeVisible();
    await expect(page.getByRole("button", { name: "New puzzle" })).toBeVisible();
    await expect(page.getByRole("button", { name: "New group" })).toBeVisible();
    await expect(page.getByLabel("Sort by").first()).toBeVisible();
    await expect(page.getByRole("button", { name: /^Filter and sort/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Login", exact: true })).toHaveCount(0);
  });
});
