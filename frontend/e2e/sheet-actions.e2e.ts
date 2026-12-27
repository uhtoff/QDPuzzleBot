// Unlink and bin on a listed sheet: the drawer's Sheets list and the hunt's working sheets.
import { DUCK_POND, HUNT_UID } from "./fakeApi";
import { escape, expect, openBoard, openDrawer, quiet, test } from "./helpers";

const sheet = (id: number, name: string, extra = {}) => ({
  id, name, page_id: String(id), url: `https://docs.google.com/spreadsheets/d/x/edit#gid=${id}`, manual: false, ...extra,
});

test("a puzzle's sheet: unlink goes at once, the bin asks first", async ({ page, api }) => {
  api.eachCopy(DUCK_POND, (p) => {
    p.sheets = [sheet(801, "made"), sheet(802, "registered", { manual: true, registered: true }), sheet(803, "spare")];
  });
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  const drawer = page.getByRole("dialog", { name: "Duck Pond", exact: true });
  const ask = page.getByRole("dialog", { name: "Delete sheet" });

  await drawer.getByRole("button", { name: "Unlink sheet made" }).click();
  await expect(drawer.getByText("made", { exact: true })).toHaveCount(0);

  await drawer.getByRole("button", { name: "Delete sheet registered" }).click();
  await expect(ask).toContainText('Delete "registered"');
  await quiet(page);
  await escape(page);                                   // closes the question, not the drawer
  await expect(ask).toHaveCount(0);
  await expect(drawer.getByText("registered", { exact: true })).toBeVisible();
  await drawer.getByRole("button", { name: "Delete sheet registered" }).click();
  await ask.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(drawer.getByText("registered", { exact: true })).toHaveCount(0);
  await expect(drawer.getByText("spare", { exact: true })).toBeVisible();

  expect(api.mutations().map((m) => [m.method, m.path])).toEqual([
    ["POST", `/api/puzzles/${DUCK_POND}/sheets/801/unlink`],
    ["DELETE", `/api/puzzles/${DUCK_POND}/sheets/802`],
  ]);
});

test("a refused unlink says so and puts the sheet back", async ({ page, api }) => {
  api.eachCopy(DUCK_POND, (p) => { p.sheets = [sheet(801, "made")]; });
  api.sheetRefusal = { status: 404, body: { error: "sheet_not_found" } };
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  const drawer = page.getByRole("dialog", { name: "Duck Pond", exact: true });
  await drawer.getByRole("button", { name: "Unlink sheet made" }).click();
  await expect(page.getByText("That sheet no longer exists", { exact: false })).toBeVisible();
  await expect(drawer.getByText("made", { exact: true })).toBeVisible();
});

for (const width of [1280, 360]) {
  test(`the hunt's working sheets have the same pair (${width}px)`, async ({ page, api }) => {
    await page.setViewportSize({ width, height: 740 });
    api.detail.hunt_sheets = [sheet(811, "alt text"), sheet(812, "spare ".repeat(12).trim())];
    await openBoard(page);
    const open = page.getByRole("button", { name: /^Hunt working sheets/ });
    await open.click();
    await page.getByRole("button", { name: "Unlink sheet alt text" }).click();
    await expect(page.getByRole("button", { name: "Hunt working sheets (1)" })).toBeVisible();
    await page.getByRole("button", { name: /^Delete sheet spare/ }).click();
    await page.getByRole("dialog", { name: "Delete sheet" }).getByRole("button", { name: "Delete", exact: true }).click();
    await expect(page.getByRole("button", { name: "Hunt working sheets (0)" })).toBeVisible();
    expect(api.mutations().map((m) => [m.method, m.path])).toEqual([
      ["POST", `/api/hunts/${HUNT_UID}/sheets/811/unlink`],
      ["DELETE", `/api/hunts/${HUNT_UID}/sheets/812`],
    ]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}
