// Manage → Unregistered tabs: matching hand-added tabs to their puzzles (!register_sheet).
import { DUCK_POND, HUNT_UID } from "./fakeApi";
import { expect, openBoard, openDrawer, test } from "./helpers";

const tab = (page_id: string, title: string, puzzle_id: number | null = null) => ({
  spreadsheet_id: "main", page_id, title, place: "the hunt's spreadsheet", puzzle_id,
  url: `https://docs.google.com/spreadsheets/d/main/edit#gid=${page_id}`,
});
const PATH = `/api/hunts/${HUNT_UID}/unregistered-tabs`;

test("suggested and chosen tabs are registered in turn; a refused one stays", async ({ page, api }) => {
  api.unregisteredTabs = [tab("11", "Duck Pond grid", DUCK_POND), tab("12", "alt text"), tab("13", "gone"), tab("14", "mystery")];
  await openBoard(page);
  await page.locator(".hunt-view-tabs").getByText("Manage", { exact: true }).click();
  const rows = page.getByTestId("unregistered-tab");
  await expect(rows).toHaveCount(0);                    // nothing is read until asked
  await page.getByRole("button", { name: "Find tabs" }).click();
  await expect(rows).toHaveCount(4);
  await expect(page.getByRole("textbox", { name: "Puzzle for Duck Pond grid" })).toHaveValue("Duck Pond");

  for (const title of ["alt text", "gone"]) {
    await page.getByRole("textbox", { name: `Puzzle for ${title}` }).click();
    await page.getByRole("option", { name: "The hunt" }).click();
  }
  api.unregisteredTabs = api.unregisteredTabs.filter((t) => t.title !== "gone");   // deleted meanwhile
  await page.getByRole("button", { name: "Register 3 tabs" }).click();

  await expect(page.getByText("Registered 2 tabs.")).toBeVisible();
  await expect(page.getByText(/^gone: That tab isn't there any more/)).toBeVisible();
  await expect(rows).toHaveCount(2);
  expect(api.mutations()).toEqual([
    { method: "POST", path: PATH, body: { spreadsheet_id: "main", page_id: "11", puzzle_id: DUCK_POND } },
    { method: "POST", path: PATH, body: { spreadsheet_id: "main", page_id: "12", puzzle_id: null } },
    { method: "POST", path: PATH, body: { spreadsheet_id: "main", page_id: "13", puzzle_id: null } },
  ]);

  // A wrong match can be undone from the drawer.
  await page.locator(".hunt-view-tabs").getByText("All puzzles", { exact: true }).click();
  await openDrawer(page, "Duck Pond");
  const drawer = page.getByRole("dialog", { name: "Duck Pond", exact: true });
  await expect(drawer.getByText("Duck Pond grid")).toBeVisible();
  await drawer.getByRole("button", { name: "Unlink sheet Duck Pond grid" }).click();
  await expect(drawer.getByText("Duck Pond grid")).toHaveCount(0);
});

test("the rows fit a phone", async ({ page, api }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  api.unregisteredTabs = [tab("11", "a very long tab name ".repeat(6), DUCK_POND)];
  await openBoard(page);
  await page.getByRole("textbox", { name: "View" }).click();
  await page.getByRole("option", { name: "Manage" }).click();
  await page.getByRole("button", { name: "Find tabs" }).click();
  await expect(page.getByTestId("unregistered-tab")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
