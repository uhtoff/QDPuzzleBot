// The hunt's Matching panel and plain groups (no meta): they are listed under the metas, a tap
// puts the whole puzzle in one, and what is in one is no longer unassigned.
import { type FakeApi, HUNT_UID, ORIGIN } from "./fakeApi";
import { expect, test } from "./helpers";
import type { Page } from "@playwright/test";

const LOST_PROPERTY = 42;

function addPlainGroup(api: FakeApi) {
  const like = api.detail.board.find((g) => g.name === "The Midway")!;
  api.detail.board.push({
    ...like, tag_group_id: 77, name: "Round 3", group_code: "RNDTRE", group_type: "Group", target_puzzle_id: 0,
    puzzles: [], num_feeders: 0, num_solved_feeders: 0, expected_feeding_answers: null, target_solution: null, target_solved: false,
  });
}

async function openMatching(page: Page) {
  await page.goto(`${ORIGIN}/hunts/${HUNT_UID}?view=arrange`);
  await page.getByText("Arrange", { exact: true }).first().click();
  await page.getByRole("button", { name: /^Matching/ }).click();
  await expect(page.getByTestId("matching-panel")).toBeVisible();
}

test("a puzzle goes into a plain group, leaves the count, and Undo brings it back", async ({ page, api }) => {
  addPlainGroup(api);
  await openMatching(page);
  const panel = page.getByTestId("matching-panel");
  const count = panel.getByText(/^Unassigned \d+$/);
  const before = Number((await count.innerText()).split(" ")[1]);
  const row = panel.getByTestId(`row-p:${LOST_PROPERTY}`);
  const group = panel.getByRole("button").filter({ has: page.getByText("Round 3", { exact: true }) });
  await expect(group).toContainText("0");

  await row.click();
  await group.click();
  await expect(count).toHaveText(`Unassigned ${before - 1}`);
  await expect(row).toHaveCount(0);
  await expect(group).toContainText("1");
  await expect.poll(() => api.mutations()).toEqual([
    { method: "POST", path: `/api/puzzles/${LOST_PROPERTY}/meta`, body: { group_code: "RNDTRE", mode: "add", edge: "none" } },
  ]);

  await page.getByRole("button", { name: "Undo" }).click();
  await expect(count).toHaveText(`Unassigned ${before}`);
  await expect(row).toBeVisible();
});

test("Show: Other puzzles takes the metas' own answers out of the Unassigned number", async ({ page }) => {
  await openMatching(page);
  const panel = page.getByTestId("matching-panel");
  const count = panel.getByText(/^Unassigned \d+$/);
  const all = Number((await count.innerText()).split(" ")[1]);
  await panel.getByText("Target puzzles", { exact: true }).click();
  await expect(count).not.toHaveText(`Unassigned ${all}`);
  const targets = Number((await count.innerText()).split(" ")[1]);
  expect(targets).toBeGreaterThan(0);
  await panel.getByText("Other puzzles", { exact: true }).click();
  await expect(count).toHaveText(`Unassigned ${all - targets}`);
});
