// N. The board at phone width (390px). The search box stays in view and the filters open
// from one button; the hunt's progress bar and voice badge are not drawn; New puzzle and
// New group are one menu; the hunt site's login opens from a button on the links' row.
import { expect, openBoard, openByGroup, test } from "./helpers";

test.describe("N. board on a phone @phone", () => {
  test("the filters open from Filter and sort, which counts what is in use", async ({ page }) => {
    await openByGroup(page);
    const button = page.getByRole("button", { name: /^Filter and sort/ });
    // Folded away, the controls are still in the page at no height, marked hidden and
    // inert: so "folded" is asked of that marking, not of the controls' own boxes.
    const folded = page.locator("[aria-hidden=true][inert]").filter({ has: page.getByLabel("Sort by") });
    await expect(page.getByLabel("Search")).toBeVisible();
    await expect(folded).toHaveCount(1);
    await expect(page.getByLabel("Sort by").first()).not.toBeInViewport();
    await expect(button).toHaveText("Filter and sort");

    await button.click();
    await expect(folded).toHaveCount(0);
    await expect(page.getByLabel("Sort by").first()).toBeInViewport();
    await page.getByText("Hide solved", { exact: true }).click();
    await expect(button).toHaveText("Filter and sort (1)");
    await page.getByLabel("Sort by").first().click();
    await page.getByRole("option", { name: "Status", exact: true }).click();
    await expect(button).toHaveText("Filter and sort (2)");

    // Folded away again, the count still says two things are set.
    await button.click();
    await expect(folded).toHaveCount(1);
    await expect(button).toHaveText("Filter and sort (2)");
  });

  test("the hunt's bar and voice badge are not drawn, and the solved count is text", async ({ page }) => {
    await openBoard(page);
    await expect(page.getByText(/^\d+\/\d+ solved$/)).toBeVisible();
    await expect(page.getByRole("progressbar")).toHaveCount(0);
    await expect(page.getByLabel("Join hunt voice")).toHaveCount(0);
  });

  test("New offers Puzzle and Group, and Puzzle opens the New puzzle window", async ({ page }) => {
    await openBoard(page);
    await expect(page.getByRole("button", { name: "New puzzle" })).toHaveCount(0);
    await page.getByRole("button", { name: "New", exact: true }).click();
    await expect(page.getByRole("menuitem", { name: "Group", exact: true })).toBeVisible();
    await page.getByRole("menuitem", { name: "Puzzle", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "New puzzle" })).toBeVisible();
  });

  test("the login opens from its button, with the password still hidden", async ({ page }) => {
    await openBoard(page);
    await expect(page.getByText("quarantine-team")).toHaveCount(0);
    await page.getByRole("button", { name: "Login", exact: true }).click();
    await expect(page.getByText("quarantine-team", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Copy password" })).toBeVisible();
    await expect(page.getByText("carousel-42")).toHaveCount(0);
  });
});
