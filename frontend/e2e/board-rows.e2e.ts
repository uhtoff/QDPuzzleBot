// R. The board's rows keep colour for state. Row buttons are grey until pointed at. An
// unsolved row is light blue, and a row with people in voice has its own stronger tint; a
// solved row has no background and a dimmed name. In the fake's open group, The Midway:
// Guess Your Weight is Stuck, Duck Pond and Strongman's Bell are open, Cotton Candy Colours
// has two people in voice, Ring Toss and Hall of Mirrors are solved.
import type { Locator, Page } from "@playwright/test";
import { expect, openBoard, openByGroup, test } from "./helpers";

const row = (page: Page, name: string) => page.locator("tr", { hasText: name }).first();
// The Status cell's, the first of the two: a solved row says Solved for its priority as well.
const pill = (page: Page, name: string, status: string) =>
  row(page, name).locator(".mantine-Badge-root", { hasText: status }).first();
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

  test("an unsolved row is light blue; a solved row has a dimmed name and no such background", async ({ page }) => {
    await openByGroup(page);
    // Neighbouring rows, so one is striped and one is not: the blue replaces the stripe.
    const blue = await css(row(page, "Duck Pond"), "backgroundColor");
    await expect(row(page, "Guess Your Weight")).toHaveCSS("background-color", blue);
    await expect(row(page, "Strongman's Bell")).toHaveCSS("background-color", blue);
    await expect(row(page, "Ring Toss")).not.toHaveCSS("background-color", blue);
    await expect(row(page, "Hall of Mirrors")).not.toHaveCSS("background-color", blue);
    const greenWash = await css(pill(page, "Ring Toss", "Solved"), "backgroundColor");
    await expect(row(page, "Ring Toss")).not.toHaveCSS("background-color", greenWash);

    const dimmed = await css(page.getByText("3/8 answers"), "color");
    await expect(row(page, "Ring Toss").getByText("Ring Toss", { exact: true })).toHaveCSS("color", dimmed);
    await expect(row(page, "Duck Pond").getByText("Duck Pond", { exact: true })).not.toHaveCSS("color", dimmed);
  });

  test("a row with people in voice has its own tint among the blue rows", async ({ page }) => {
    await openBoard(page);
    const blue = await css(row(page, "Duck Pond"), "backgroundColor");
    const voice = row(page, "Cotton Candy Colours");
    await expect(voice.getByText("2", { exact: true }).first()).toBeVisible();
    await expect(voice).not.toHaveCSS("background-color", blue);
    await expect(voice).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  });

  test("pointing at an unsolved row still highlights it", async ({ page }) => {
    await openBoard(page);
    const duck = row(page, "Duck Pond");
    const blue = await css(duck, "backgroundColor");
    await duck.getByText("Duck Pond", { exact: true }).hover();
    await expect(duck).not.toHaveCSS("background-color", blue);
  });

  test("names are set in the dashboard's own face and answers in its mono", async ({ page }) => {
    await openBoard(page);
    await page.evaluate(() => document.fonts.ready);
    const loaded = await page.evaluate(() => {
      const families: string[] = [];
      document.fonts.forEach((f) => { if (f.status === "loaded") families.push(f.family.replace(/['"]/g, "")); });
      return families;
    });
    expect(loaded).toContain("Atkinson Hyperlegible Next Variable");
    expect(loaded).toContain("Atkinson Hyperlegible Mono Variable");
    await expect(row(page, "Duck Pond").getByText("Duck Pond", { exact: true }))
      .toHaveCSS("font-family", /^"?Atkinson Hyperlegible Next Variable/);
    await expect(row(page, "Ring Toss").getByText("HOOPLA", { exact: true }))
      .toHaveCSS("font-family", /^"?Atkinson Hyperlegible Mono Variable/);
  });

  // A badge's words come from a fixed list, so none is ever cut short with "…": the name
  // beside it wraps, or its column takes the room.
  const whole = (label: Locator) => label.evaluate((node) => node.scrollWidth <= node.clientWidth);
  const label = (page: Page, text: string) => page.locator(".mantine-Badge-label:visible", { hasText: text }).first();

  test("no status or kind label is cut short on All puzzles in a narrower window", async ({ page }) => {
    await page.setViewportSize({ width: 1100, height: 900 });
    await openBoard(page);
    await page.locator(".hunt-view-tabs").getByText("All puzzles", { exact: true }).click();
    for (const text of ["Needs Extraction", "CAPSTONE", "MINIMETA", "In Progress"]) {
      await expect(label(page, text)).toBeVisible();
      expect(await whole(label(page, text)), text).toBe(true);
    }
  });

  test("no label is cut short on any Arrange card", async ({ page }) => {
    await openBoard(page);
    await page.locator(".hunt-view-tabs").getByText("Arrange", { exact: true }).click();
    // Every card, not the first: the one with the longest name is the one that was cut.
    await expect(label(page, "2 groups")).toBeVisible();
    const cut = await page.locator(".mantine-Badge-label:visible").evaluateAll((nodes) =>
      nodes.filter((n) => n.scrollWidth > n.clientWidth).map((n) => n.textContent));
    expect(cut).toEqual([]);
    expect(await page.locator(".mantine-Badge-label:visible", { hasText: "2 groups" }).count()).toBeGreaterThan(1);
    // The counts are written as they are said, "2 of 2" and "2 groups" (user, 2026-12-25:
    // "2 groups" kept its capitals until asked about; only kind badges keep theirs).
    await expect(label(page, "2 of 2")).toHaveCSS("text-transform", "none");
    await expect(label(page, "2 groups")).toHaveCSS("text-transform", "none");
  });
});
