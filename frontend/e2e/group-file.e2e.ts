// G. A group's file (sheet engine stage 4): the drawer's "where is this sheet" line with its
// one move, and the group menu's Collect. The fake hunt is a files hunt: every puzzle starts
// in a file of its own. The Midway (group 11, target puzzle 101) has seven other members.
import type { Page } from "@playwright/test";
import { DUCK_POND } from "./fakeApi";
import { expect, openBoard, openDrawer, test } from "./helpers";

const MIDWAY_GROUP = 11;
const drawer = (page: Page, name: string) => page.getByRole("dialog", { name, exact: true });
const moveButton = (page: Page) => page.getByRole("button", { name: "Move sheet into a group's file…" });
const backButton = (page: Page) => page.getByRole("button", { name: "Give it its own file again…" });

test.describe("G. a group's file", () => {
  test("moving a sheet into its group's file changes the drawer's line and its move", async ({ page, api }) => {
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    const d = drawer(page, "Duck Pond");
    await expect(d.getByText("In a file of its own")).toBeVisible();
    await expect(backButton(page)).toHaveCount(0);

    await moveButton(page).click();
    const dialog = page.getByRole("dialog", { name: "Move sheet: Duck Pond" });
    await expect(dialog.getByText("Its link will change.")).toBeVisible();
    await expect(dialog.getByText("Into The Midway's file.")).toBeVisible();
    await dialog.getByRole("button", { name: "Move sheet", exact: true }).click();

    // The dialog closes at once; the line follows the server's board event.
    await expect(dialog).toHaveCount(0);
    await expect.poll(() => api.mutations()).toEqual([
      { method: "POST", path: `/api/puzzles/${DUCK_POND}/sheet/move`, body: { tag_group_id: MIDWAY_GROUP } },
    ]);
    await expect(d.getByText("In The Midway's file")).toBeVisible();
    await expect(d.getByText("In a file of its own")).toHaveCount(0);
    await expect(moveButton(page)).toHaveCount(0);
    await expect(backButton(page)).toBeVisible();
    // The Midway had no file: the toast says its target's file became the group's.
    await expect(page.getByText(/The Midway's own file is now the group's file\./)).toBeVisible();
  });

  test("giving it its own file again puts the line and the move back", async ({ page, api }) => {
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    await moveButton(page).click();
    await page.getByRole("dialog", { name: "Move sheet: Duck Pond" }).getByRole("button", { name: "Move sheet", exact: true }).click();
    await backButton(page).click();
    const dialog = page.getByRole("dialog", { name: "Own file again: Duck Pond" });
    await expect(dialog.getByText("It stays in its own file from now on, whatever it is tagged onto.")).toBeVisible();
    await dialog.getByRole("button", { name: "Give it its own file", exact: true }).click();

    await expect.poll(() => api.mutations().map((r) => r.path)).toEqual([
      `/api/puzzles/${DUCK_POND}/sheet/move`, `/api/puzzles/${DUCK_POND}/sheet/own`,
    ]);
    await expect(drawer(page, "Duck Pond").getByText("In a file of its own")).toBeVisible();
    await expect(moveButton(page)).toBeVisible();
  });

  test("a refusal is shown in the server's words and nothing changes", async ({ page, api }) => {
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    api.failNext("sheet_move", 400, { error: "sheets_error", message: "Google Sheets failed part-way. Nothing has changed; try again." });
    await moveButton(page).click();
    await page.getByRole("dialog", { name: "Move sheet: Duck Pond" }).getByRole("button", { name: "Move sheet", exact: true }).click();
    await expect(page.getByText(/Couldn't move "Duck Pond"'s sheet: Google Sheets failed part-way/)).toBeVisible();
    await expect(drawer(page, "Duck Pond").getByText("In a file of its own")).toBeVisible();
  });

  test("a solved puzzle says where its sheet is and offers no move", async ({ page }) => {
    await openBoard(page);
    await openDrawer(page, "Ring Toss");
    await expect(drawer(page, "Ring Toss").getByText("In a file of its own")).toBeVisible();
    await expect(moveButton(page)).toHaveCount(0);
  });

  test("someone who cannot manage the hunt sees the line and no move", async ({ page, api }) => {
    api.canManage = false;
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    await expect(drawer(page, "Duck Pond").getByText("In a file of its own")).toBeVisible();
    await expect(moveButton(page)).toHaveCount(0);
  });

  test("a group's target, once its file is the group's, has no way out of it", async ({ page }) => {
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    await moveButton(page).click();
    await page.getByRole("dialog", { name: "Move sheet: Duck Pond" }).getByRole("button", { name: "Move sheet", exact: true }).click();
    await expect(backButton(page)).toBeVisible();
    await page.keyboard.press("Escape");
    await openDrawer(page, "The Midway");
    await expect(drawer(page, "The Midway").getByText("In The Midway's file")).toBeVisible();
    await expect(backButton(page)).toHaveCount(0);
    await expect(moveButton(page)).toHaveCount(0);
  });

  test("Collect says how many links change, then the board shows the group's file", async ({ page, api }) => {
    await openBoard(page);
    await page.getByText("Arrange", { exact: true }).first().click();
    const column = page.locator("[data-group-id='11']");
    await (await column.count() ? column : page.locator("body")).getByLabel("Group actions").first().click();
    await page.getByRole("menuitem", { name: "Collect this group's sheets…" }).click();
    const dialog = page.getByRole("dialog", { name: /^Collect .*'s sheets$/ });
    const title = (await dialog.getByRole("heading").first().textContent()) ?? "";
    const groupName = title.replace(/^Collect /, "").replace(/'s sheets$/, "");
    const group = api.detail.board.find((g) => g.name === groupName)!;
    const expected = group.puzzles.filter((p) => p.id !== group.target_puzzle_id).length;
    await expect(dialog.getByText(`${expected} link${expected === 1 ? "" : "s"} will change`)).toBeVisible();
    await dialog.getByRole("button", { name: new RegExp(`^Collect ${expected} sheet`) }).click();

    await expect.poll(() => api.mutations()).toEqual([
      { method: "POST", path: `/api/tag_groups/${group.tag_group_id}/collect-sheets`, body: null },
    ]);
    await expect(page.getByText(new RegExp(`Collecting ${expected} sheets? into ${groupName}'s file`))).toBeVisible();
    // Every member is in the group's file now, so a second Collect has nothing to do.
    await expect.poll(() => group.puzzles.every((p) => p.sheet_file?.kind === "group")).toBe(true);
    await page.getByLabel("Group actions").first().click();
    await expect(page.getByRole("menuitem", { name: "Collect this group's sheets…" })).toBeDisabled();
  });
});
