// Priority on the board: picked on a puzzle or beside a group's heading, followed by what feeds
// it, never below what it feeds, and "Solved" on what is done.
import type { Page } from "@playwright/test";
import { type FakeApi } from "./fakeApi";
import { expect, openBoard, openByGroup, test } from "./helpers";

const MIDWAY_GROUP_TARGET = 101;
const heading = (page: Page, api: FakeApi, name: string) => {
  const at = api.detail.board.filter((g) => g.priority).findIndex((g) => g.name === name);
  return page.getByTestId("group-priority").nth(at);
};
const row = (page: Page, name: string) => page.locator("tr:visible", { hasText: name }).first();
const midway = (api: FakeApi) => api.detail.board.find((g) => g.target_puzzle_id === MIDWAY_GROUP_TARGET)!;

test("a priority picked beside the heading shows at once, and what feeds it follows", async ({ page, api }) => {
  await openByGroup(page);
  const picker = heading(page, api, "The Midway");
  await expect(picker).toHaveText("High");

  const hold = api.hold("group_priority");
  await picker.getByText("High").click();
  await page.getByRole("menuitem", { name: "Very high" }).click();
  await hold.arrived;
  await expect(picker).toHaveText("Very High");        // before the server has answered
  hold.release();
  // The group stayed open: the badge is beside the button that folds it, not in it.
  await expect(row(page, "Duck Pond")).toBeVisible();
  await page.getByText("All puzzles", { exact: true }).first().click();
  await expect(row(page, "Duck Pond").getByText("Very High", { exact: true })).toBeVisible();
  expect(api.mutations()).toEqual([
    { method: "POST", path: `/api/tag_groups/${midway(api).tag_group_id}/priority`, body: { priority: "very high" } },
  ]);
});

test("lower than what it feeds is greyed, with the reason; higher can be picked and given up", async ({ page }) => {
  await openBoard(page);
  const duck = row(page, "Duck Pond");
  await duck.getByText("High", { exact: true }).click();
  await expect(page.getByRole("menuitem", { name: "Low" })).toBeDisabled();
  await expect(page.getByRole("menuitem", { name: "Medium" })).toBeDisabled();
  await expect(page.getByText("No lower: The Midway is High")).toBeVisible();
  await page.getByRole("menuitem", { name: "Very high" }).click();
  await expect(duck.getByText("Very High", { exact: true })).toBeVisible();

  await duck.getByText("Very High", { exact: true }).click();
  await page.getByRole("menuitem", { name: "Not set by hand (High)" }).click();
  await expect(duck.getByText("High", { exact: true })).toBeVisible();
});

test("a refused priority goes back, with the server's reason", async ({ page, api }) => {
  await openByGroup(page);
  const picker = heading(page, api, "The Midway");
  api.failNext("group_priority", 409, { error: "priority_too_low", message: "The Ringmaster's Secret is Very high." });
  await picker.getByText("High").click();
  await page.getByRole("menuitem", { name: "Low" }).click();
  await expect(page.getByText("The Ringmaster's Secret is Very high.")).toBeVisible();
  await expect(picker).toHaveText("High");
});

test("a solved group says Solved, and its badge opens nothing", async ({ page, api }) => {
  await openByGroup(page);
  const done = heading(page, api, "The Big Top");
  await expect(done).toHaveText("Solved");
  await done.getByText("Solved").click();
  await expect(page.getByRole("menuitem")).toHaveCount(0);
});

test("the heading has room for the badge on a phone @phone", async ({ page, api }) => {
  await openByGroup(page);
  const picker = heading(page, api, "The Midway");
  await expect(picker).toHaveText("High");
  const box = (await picker.boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: "test-results/priority-phone.png" });
});
