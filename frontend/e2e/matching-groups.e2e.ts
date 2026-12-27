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

test("Show starts on Non-target puzzles, which leaves the metas' own answers out of the number", async ({ page }) => {
  await openMatching(page);
  const panel = page.getByTestId("matching-panel");
  const count = panel.getByText(/^Unassigned \d+$/);
  const read = async () => Number((await count.innerText()).split(" ")[1]);
  await expect(panel.getByRole("radio", { name: "Non-target puzzles" })).toBeChecked();
  const others = await read();
  await expect(page.getByRole("button", { name: /^Matching/ })).toContainText(`${others} unassigned`);
  await expect(panel.getByTitle(/^Target of /)).toHaveCount(0);

  await panel.getByText("Target puzzles", { exact: true }).click();
  await expect(count).not.toHaveText(`Unassigned ${others}`);
  const targets = await read();
  expect(targets).toBeGreaterThan(0);
  await expect(panel.getByTitle(/^Target of /).first()).toBeVisible();

  await panel.getByText("All puzzles", { exact: true }).click();
  await expect(count).toHaveText(`Unassigned ${others + targets}`);
  // The button follows Show, so the two never disagree.
  await expect(page.getByRole("button", { name: /^Matching/ })).toContainText(`${others + targets} unassigned`);
});

test("a meta's Assigned count lists a target's answer on it, whatever Show says", async ({ page, api }) => {
  // The Big Top's solved target has its answer on The Midway.
  const [midway, bigTop] = ["The Midway", "The Big Top"].map((name) => api.detail.board.find((g) => g.name === name)!);
  const copies = api.detail.board.flatMap((g) => g.puzzles).filter((p) => p.id === bigTop.target_puzzle_id);
  expect(copies[0].answers.length).toBeGreaterThan(0);
  for (const p of copies) p.answers[0].placements = [midway.tag_group_id];

  await openMatching(page);
  const panel = page.getByTestId("matching-panel");
  const show = (name: string) => panel.getByRole("radio", { name });
  const placed = panel.getByTestId(`row-a:${copies[0].id}:${copies[0].answers[0].id}`);
  await panel.getByText("All", { exact: true }).click();
  await expect(placed).toHaveCount(0);

  await panel.locator("tr", { hasText: "The Midway" }).filter({ has: page.getByTitle("Show these") })
    .getByTitle("Show these").click();
  await expect(placed).toBeVisible();
  await expect(show("All puzzles")).toBeChecked();
  await expect(show("Non-target puzzles")).toBeDisabled();

  await panel.getByText("Unassigned", { exact: true }).click();
  await expect(show("Non-target puzzles")).toBeChecked();
});
