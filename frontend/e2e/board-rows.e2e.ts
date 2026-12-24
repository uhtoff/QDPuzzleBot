// R. The board's rows keep colour for state. Row buttons are grey until pointed at; a
// solved row is marked by its dimmed name, not a background. In the fake's open group,
// The Midway: Guess Your Weight is Stuck, Duck Pond is open, Ring Toss is solved.
import type { Locator, Page } from "@playwright/test";
import { expect, openBoard, test } from "./helpers";

const row = (page: Page, name: string) => page.locator("tr", { hasText: name }).first();
const pill = (page: Page, name: string, status: string) =>
  row(page, name).locator(".mantine-Badge-root", { hasText: status });
const css = (el: Locator, prop: "color" | "backgroundColor") =>
  el.evaluate((node, p) => getComputedStyle(node)[p], prop);

test.describe("R. board rows", () => {
  test("Mark solved turns the Solved pill's green only when pointed at", async ({ page }) => {
    await openBoard(page);
    const green = await css(pill(page, "Ring Toss", "Solved"), "color");
    const solve = row(page, "Guess Your Weight").getByRole("button", { name: "Solve", exact: true });
    await expect(solve).not.toHaveCSS("color", green);
    await solve.hover();
    await expect(solve).toHaveCSS("color", green);
  });

  test("Mark unsolved turns the Stuck pill's red only when pointed at", async ({ page }) => {
    await openBoard(page);
    const red = await css(pill(page, "Guess Your Weight", "Stuck"), "color");
    const unsolve = row(page, "Ring Toss").getByRole("button", { name: "Unsolve", exact: true });
    await expect(unsolve).not.toHaveCSS("color", red);
    await unsolve.hover();
    await expect(unsolve).toHaveCSS("color", red);
  });

  test("a solved row has a dimmed name and no green background", async ({ page }) => {
    await openBoard(page);
    const dimmed = await css(page.getByText("3/7 feeders solved"), "color");
    await expect(row(page, "Ring Toss").getByText("Ring Toss", { exact: true })).toHaveCSS("color", dimmed);
    await expect(row(page, "Duck Pond").getByText("Duck Pond", { exact: true })).not.toHaveCSS("color", dimmed);
    const greenWash = await css(pill(page, "Ring Toss", "Solved"), "backgroundColor");
    await expect(row(page, "Ring Toss")).not.toHaveCSS("background-color", greenWash);
  });
});
