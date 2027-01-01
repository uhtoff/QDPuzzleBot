// The drawer's "Add a template" menu: a ready-made sheet for a type of puzzle.
import { DUCK_POND } from "./fakeApi";
import { escape, expect, openBoard, openDrawer, quiet, test } from "./helpers";

const NAMES = ["Basic Crossword", "Split Ends", "1-2-3 Crossword", "Dropquote", "Acrostic", "Rows Garden", "Wordle",
  "Word Bank", "Hex Grid", ...[7, 9, 11, 13, 15].map((n) => `Marching Band ${n}x${n}`)];
const TEMPLATES = NAMES.map((name, i) => ({ id: String(i), name }));

for (const width of [1280, 360]) {
  test(`one click adds the template to the puzzle's sheets (${width}px)`, async ({ page, api }) => {
    await page.setViewportSize({ width, height: 740 });
    api.templates = TEMPLATES;
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    const drawer = page.getByRole("dialog", { name: "Duck Pond", exact: true });
    await drawer.getByRole("button", { name: "Add a template" }).click();
    await expect(page.getByRole("menuitem")).toHaveText(NAMES);
    await quiet(page);
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/menu-${width}.png` });

    await escape(page);                                 // closes the menu, not the drawer
    await expect(page.getByRole("menuitem")).toHaveCount(0);
    await expect(drawer).toBeVisible();

    await drawer.getByRole("button", { name: "Add a template" }).click();
    await page.getByRole("menuitem", { name: "Marching Band 15x15" }).click();
    await expect(drawer.getByRole("link", { name: "Marching Band 15x15" })).toBeVisible();
    await expect(page.getByText("Added Marching Band 15x15 to Duck Pond.")).toBeVisible();
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/added-${width}.png` });
    expect(api.mutations().map((m) => [m.method, m.path, m.body])).toEqual([
      ["POST", `/api/puzzles/${DUCK_POND}/sheets`, { template: "13" }]]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}

test("a refusal says why and adds nothing", async ({ page, api }) => {
  api.templates = TEMPLATES;
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  const drawer = page.getByRole("dialog", { name: "Duck Pond", exact: true });
  await drawer.getByRole("button", { name: "Add a template" }).click();
  api.templates = [];                                   // taken out of the workbook meanwhile
  await page.getByRole("menuitem", { name: "Acrostic" }).click();
  await expect(page.getByText("Couldn't add Acrostic: That template isn't there any more", { exact: false })).toBeVisible();
  await expect(drawer.getByRole("link", { name: "Acrostic" })).toHaveCount(0);
});

test("no menu on a solved puzzle, or on a site with no templates", async ({ page, api }) => {
  await openBoard(page);
  await openDrawer(page, "Duck Pond");
  const drawer = page.getByRole("dialog", { name: "Duck Pond", exact: true });
  await expect(drawer.getByPlaceholder("New sheet name (optional)")).toBeVisible();
  await quiet(page);
  await expect(drawer.getByRole("button", { name: "Add a template" })).toHaveCount(0);

  api.templates = TEMPLATES;
  api.eachCopy(DUCK_POND, (p) => { p.solved = true; });
  await page.reload();                                  // the drawer comes back with the page
  await expect(drawer.getByText("No additional sheets.")).toBeVisible();
  await quiet(page);
  await expect(drawer.getByRole("button", { name: "Add a template" })).toHaveCount(0);
});
