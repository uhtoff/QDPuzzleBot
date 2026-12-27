// V. Which view the board opens on: All puzzles, the leftmost, the first time; then the one
// last used in that hunt, in this browser (user, 2026-12-27).
import { expect, openBoard, test } from "./helpers";

test("a hunt opens on All puzzles first, then on the view last used there", async ({ page }) => {
  const tabs = page.locator(".hunt-view-tabs");
  const chosen = tabs.locator("input:checked");
  await openBoard(page);
  await expect(tabs.locator("input").first()).toHaveValue("all");
  await expect(chosen).toHaveValue("all");
  await expect(page.getByText("3/7 feeders solved")).toHaveCount(0);

  await tabs.getByText("By group", { exact: true }).click();
  await expect(page.getByText("3/7 feeders solved")).toBeVisible();
  await page.reload();
  await expect(page.getByText("3/7 feeders solved")).toBeVisible();
  await expect(chosen).toHaveValue("board");
});
