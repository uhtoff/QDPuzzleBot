// P. The phone layout (390 × 844, the "phone" project): a full-screen dialog, two tabs and a
// bottom sheet for placing the selected answer.
import type { Page } from "@playwright/test";
import { FORTUNE, ID, STAR, WHEEL } from "./fakeApi";
import {
  answerRow, escape, expect, expectClosed, expectDrawerOpen, expectOpen, expectPanelOpen, matchingDialog, miniCell, miniRow, openPanel,
  pressed, test,
} from "./helpers";

const rounded = async (b: Promise<{ x: number; y: number; width: number; height: number } | null>) => {
  const v = await b;
  return v && { x: Math.round(v.x), y: Math.round(v.y), width: Math.round(v.width), height: Math.round(v.height) };
};
const sheet = (page: Page, answer: string) => page.getByRole("dialog", { name: `Place ${answer}`, exact: true });

test.describe("P. phone @phone", () => {
  test("the dialog fills the screen, with the two tabs", async ({ page }) => {
    await openPanel(page);
    // Polled: the dialog slides in.
    await expect.poll(() => rounded(matchingDialog(page).boundingBox())).toEqual({ x: 0, y: 0, width: 390, height: 844 });
    await expect(page.getByText("Answers · 5", { exact: true })).toBeVisible();
    await expect(page.getByText("Minis · need 4", { exact: true })).toBeVisible();
  });

  test("an answer opens a bottom sheet; a mini there places it and closes it", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "SEVEN SWORDS").click();
    const s = sheet(page, "SEVEN SWORDS");
    await expect(s).toBeVisible();
    // Polled until it has slid up to the bottom edge; then its top is well below the screen's.
    await expect.poll(async () => { const b = await rounded(s.boundingBox()); return b && b.y + b.height; }).toBe(844);
    expect((await s.boundingBox())!.y).toBeGreaterThan(150); // a sheet, not a second full screen
    await s.getByRole("button", { name: /^The Wheel/ }).click();
    await expect.poll(() => api.mutations()).toEqual([
      { method: "POST", path: `/api/puzzles/${FORTUNE}/given/${ID["SEVEN SWORDS"]}/placement`, body: { mini_id: WHEEL, mode: "add" } },
    ]);
    await expect(s).toBeHidden();
    await expect(answerRow(page, "SEVEN SWORDS")).toHaveCount(0);
    await expect(page.getByText("Answers · 4", { exact: true })).toBeVisible();
  });

  test("closing the sheet by its X clears the selection", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "LANTERN").click();
    const s = sheet(page, "LANTERN");
    await expect(s).toBeVisible();
    await s.getByRole("button", { name: "Close", exact: true }).click();
    await expect(s).toBeHidden();
    await expect(pressed(page)).toHaveCount(0);
    await expect(matchingDialog(page)).toBeVisible();
    expect(api.mutations()).toEqual([]);
  });

  test("Escape with the sheet open closes the sheet and clears the selection; the next closes the dialog", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "LANTERN").click();
    const s = sheet(page, "LANTERN");
    await expectOpen(page, s, s.getByRole("button", { name: /^The Wheel/ }));
    await escape(page);
    await expectClosed(page, s);
    await expect(pressed(page)).toHaveCount(0);
    await expectPanelOpen(page);
    await escape(page);
    await expectClosed(page, matchingDialog(page));
    await expectDrawerOpen(page);
    expect(api.mutations()).toEqual([]);
  });

  test("a mini on the Minis tab starts a fill and switches to the Answers tab", async ({ page, api }) => {
    await openPanel(page);
    await page.getByText(/^Minis · need/).click();
    await miniRow(page, "The Hermit").click();
    await expect(page.getByText(/^Filling The Hermit — /)).toBeVisible();
    await expect(answerRow(page, "SEVEN SWORDS")).toBeVisible(); // the Answers tab
    await page.getByRole("button", { name: "Done" }).click();
    await expect(page.getByText(/^Filling The Hermit — /)).toBeHidden();
    expect(api.mutations()).toEqual([]);
  });

  test("an Expect edit left by switching tab leaves nothing stuck", async ({ page, api }) => {
    await openPanel(page);
    await page.getByText(/^Minis · need/).click();
    await miniCell(page, "The Star", "expect").getByRole("button").click();
    const box = page.getByRole("textbox", { name: "Expected given answers" });
    await expect(box).toBeFocused();
    await box.fill("9");
    await page.getByText(/^Answers · /).click();
    await expect(answerRow(page, "SEVEN SWORDS")).toBeVisible();
    await escape(page);
    await expect(matchingDialog(page)).toBeHidden();
    // OBSERVED: leaving the tab saves the half-typed count (the box saves on blur, as it does
    // on a desktop when you click elsewhere); nothing is left open or stuck.
    expect(api.mutations()).toEqual([{ method: "POST", path: `/api/puzzles/${STAR}/given_expected`, body: { count: 9, guess: false } }]);
  });
});
