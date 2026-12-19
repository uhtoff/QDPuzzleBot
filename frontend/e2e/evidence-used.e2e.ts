// E. The Evidence view's used rows, and an attached piece in a puzzle's image strip
// (evidence-jigsaw spec, 2026-12-19). The fake's evidence: RED CLUE and GREEN CLUE target
// The Big Top (solved), so are used without a mark; BLUE CLUE and PIECE target The Midway
// (open). PIECE carries an image and comes from Cotton Candy Colours.
import type { Page } from "@playwright/test";
import { expect, openBoard, openDrawer, test } from "./helpers";

async function openEvidence(page: Page) {
  await openBoard(page);
  await page.locator(".hunt-view-tabs").getByText("Evidence", { exact: true }).click();
  await expect(page.getByText("BLUE CLUE", { exact: true })).toBeVisible();
}
const row = (page: Page, note: string) => page.locator("tr", { has: page.getByText(note, { exact: true }) });
const showUsed = (page: Page) => page.getByLabel("Show used");
async function setShowUsed(page: Page, on: boolean) {
  await page.getByText("Show used", { exact: true }).click();
  if (on) await expect(showUsed(page)).toBeChecked();
  else await expect(showUsed(page)).not.toBeChecked();
}

test.describe("E. evidence used", () => {
  test("a row whose target is solved is hidden; Show used shows it dimmed", async ({ page }) => {
    await openEvidence(page);
    await expect(row(page, "BLUE CLUE")).toHaveCSS("opacity", "1");
    await expect(row(page, "RED CLUE")).toHaveCount(0);
    await setShowUsed(page, true);
    await expect(row(page, "RED CLUE")).toBeVisible();
    await expect(row(page, "RED CLUE")).toHaveCSS("opacity", "0.55");
    await expect(row(page, "BLUE CLUE")).toHaveCSS("opacity", "1");
  });

  test("Mark used hides the row at once, before the server answers", async ({ page, api }) => {
    await openEvidence(page);
    const held = api.hold("evidence");
    await row(page, "BLUE CLUE").getByRole("button", { name: "Mark used", exact: true }).click();
    await held.arrived;
    // The server has not answered: the row is already gone.
    await expect(row(page, "BLUE CLUE")).toHaveCount(0);
    held.release();
    await expect.poll(() => api.mutations()).toEqual([
      { method: "PATCH", path: "/api/evidence/4002", body: { used: true } },
    ]);
    // After the reply and the board event's refetch it stays hidden, and is the server's state.
    await expect.poll(() => api.evidence.find((e) => e.id === 4002)!.used).toBe(true);
    await expect(row(page, "BLUE CLUE")).toHaveCount(0);
    await setShowUsed(page, true);
    await expect(row(page, "BLUE CLUE")).toHaveCSS("opacity", "0.55");
  });

  test("Mark not used on a solved target's row keeps it once Show used is off", async ({ page, api }) => {
    await openEvidence(page);
    await setShowUsed(page, true);
    await row(page, "GREEN CLUE").getByRole("button", { name: "Mark not used", exact: true }).click();
    await expect(row(page, "GREEN CLUE")).toHaveCSS("opacity", "1");
    await expect.poll(() => api.mutations()).toEqual([
      { method: "PATCH", path: "/api/evidence/4003", body: { used: false } },
    ]);
    await setShowUsed(page, false);
    await expect(row(page, "GREEN CLUE")).toBeVisible();
    await expect(row(page, "RED CLUE")).toHaveCount(0); // the unmarked one still hides
  });

  test("when every clue the filters let through is used, the panel says so", async ({ page, api }) => {
    await openEvidence(page);
    for (const note of ["BLUE CLUE", "PIECE"]) {
      await row(page, note).getByRole("button", { name: "Mark used", exact: true }).click();
      await expect(row(page, note)).toHaveCount(0);
    }
    await expect(page.getByText("Every clue is used. Switch on Show used to see them.")).toBeVisible();
    await expect.poll(() => api.mutations().length).toBe(2);
  });

  test("an attached piece in a strip has no remove button and names its source", async ({ page }) => {
    await openBoard(page);
    await openDrawer(page, "The Midway");
    const drawer = page.getByRole("dialog", { name: "The Midway", exact: true });
    const piece = drawer.getByAltText("PIECE");
    await expect(piece).toBeVisible();
    // The thumbnail (its button and its box) is titled by its source.
    const thumb = drawer.locator("[title='Evidence from Cotton Candy Colours']").filter({ has: page.getByAltText("PIECE") });
    await expect(thumb.first()).toBeVisible();
    await expect(drawer.getByRole("button", { name: "Delete evidence" })).toHaveCount(0);
  });

  test("the same piece in its source's strip keeps its remove button", async ({ page }) => {
    await openBoard(page);
    await openDrawer(page, "Cotton Candy Colours");
    const drawer = page.getByRole("dialog", { name: "Cotton Candy Colours", exact: true });
    await expect(drawer.getByAltText("PIECE")).toBeVisible();
    await expect(drawer.getByRole("button", { name: "Delete evidence" })).toHaveCount(1);
    await expect(drawer.locator("[title='Evidence from Cotton Candy Colours']")).toHaveCount(0);
  });
});
