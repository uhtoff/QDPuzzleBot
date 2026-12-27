// G. A group's file (sheet engine stage 4): the drawer's "where is this sheet" line with its
// one move, and the group menu's Collect. The fake hunt is a files hunt: every puzzle starts
// in a file of its own. The Midway (group 11, target puzzle 101) has seven other members.
import type { Page } from "@playwright/test";
import { DUCK_POND } from "./fakeApi";
import { expect, openBoard, openByGroup, openDrawer, still, test } from "./helpers";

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

  // ---- the look (2026-12-25): nothing cut short, nothing past an edge --------------------------

  const FILE = "https://docs.google.com/spreadsheets/d/file-101";
  const FIVE = ["The Midway", "The Big Top", "The Ringmaster's Secret", "The Ferris Wheel", "The Carousel"];
  /** The Midway has a file, shared by five groups. */
  function giveMidwayAFile(api: { detail: { board: { tag_group_id: number; file_url?: string | null; file_groups?: string[]; file_edit_at?: string | null }[] } }) {
    const midway = api.detail.board.find((g) => g.tag_group_id === MIDWAY_GROUP)!;
    midway.file_url = FILE;
    midway.file_groups = FIVE;
    midway.file_edit_at = new Date().toISOString();
  }
  const whole = (el: import("@playwright/test").Locator) => el.evaluate((node) => node.scrollWidth <= node.clientWidth);

  test("the Collect dialog's points stay inside it, and its count is written as it is said", async ({ page }) => {
    await openBoard(page);
    await page.getByText("Arrange", { exact: true }).first().click();
    await page.getByLabel("Group actions").first().click();
    await page.getByRole("menuitem", { name: "Collect this group's sheets…" }).click();
    const dialog = page.getByRole("dialog", { name: /^Collect .*'s sheets$/ });
    await still(dialog);
    const items = dialog.getByRole("listitem");
    expect(await items.count()).toBeGreaterThan(3);
    // Each point's text, against the right edge of the paragraph above the list.
    const edge = (await dialog.getByText(/^Puts every puzzle in/).boundingBox())!;
    const past = await items.evaluateAll((nodes, right) => nodes
      .map((n) => (n.firstElementChild ?? n).getBoundingClientRect().right)
      .filter((r) => r > right + 0.5), edge.x + edge.width);
    expect(past).toEqual([]);
    await expect(dialog.locator(".mantine-Badge-label", { hasText: "will change" })).toHaveCSS("text-transform", "none");
  });

  /** The button, with nothing of it clipped: not its label, and not the button by the drawer. */
  async function shownWhole(button: import("@playwright/test").Locator) {
    await expect(button).toBeVisible();
    return button.evaluate((node) => {
      const inside = (el: Element | null) => !el || el.scrollWidth <= el.clientWidth;
      const body = node.closest(".mantine-Drawer-body")!.getBoundingClientRect();
      const box = node.getBoundingClientRect();
      const label = node.querySelector(".mantine-Button-label")!;
      return inside(node) && inside(node.querySelector(".mantine-Button-inner")) && inside(label)
        && label.getBoundingClientRect().right <= box.right && box.right <= body.right + 0.5;
    });
  }
  const DUCK = (api: { detail: { board: { puzzles: { id: number; sheet_file?: unknown }[] }[] } }, place: unknown) => {
    for (const g of api.detail.board) for (const p of g.puzzles) if (p.id === DUCK_POND) p.sheet_file = place;
  };

  test("the drawer's move button shows its whole label beside the longest line", async ({ page, api }) => {
    DUCK(api, { kind: "hunt", file_id: "", groups: [] });
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    await expect(drawer(page, "Duck Pond").getByText("A tab in the hunt's spreadsheet")).toBeVisible();
    expect(await shownWhole(moveButton(page))).toBe(true);
  });

  test("on a phone a group's heading keeps its name and code whole beside the file link @phone", async ({ page, api }) => {
    giveMidwayAFile(api);
    await openByGroup(page);
    const heading = page.locator(".mantine-Accordion-item", { hasText: "feeders solved" }).first();
    const link = heading.getByRole("link", { name: "Group file" });
    await expect(link).toHaveAttribute("href", FILE);
    // The icon alone: its words would take the room the name and code need.
    await expect(link).toHaveText("");
    expect(await whole(heading.locator(".mantine-Badge-label").first())).toBe(true);
    const last = (await heading.getByRole("button", { name: "Delete group" }).boundingBox())!;
    const card = (await heading.boundingBox())!;
    expect(last.x + last.width).toBeLessThanOrEqual(card.x + card.width);
  });

  test("the drawer's own-file button shows its whole label on a phone @phone", async ({ page, api }) => {
    giveMidwayAFile(api);
    DUCK(api, { kind: "group", file_id: "file-101", groups: FIVE.map((name, i) => ({ id: MIDWAY_GROUP + i, name })) });
    await openBoard(page);
    await openDrawer(page, "Duck Pond");
    await expect(drawer(page, "Duck Pond").getByText("In The Midway, The Big Top and 3 more's file")).toBeVisible();
    expect(await shownWhole(backButton(page))).toBe(true);
  });

  test("a new target's sheet choice is shown whole however many groups share the file @phone", async ({ page, api }) => {
    giveMidwayAFile(api);
    await openBoard(page);
    await page.getByRole("button", { name: "New" }).click();
    await page.getByRole("menuitem", { name: "Group" }).click();
    const dialog = page.getByRole("dialog", { name: "New group" });
    await dialog.getByRole("textbox", { name: "Type" }).click();
    await page.getByRole("option", { name: /Metapuzzle/ }).first().click();
    const choice = dialog.getByLabel("Its target puzzle's sheet");
    await expect(choice).toHaveText("A spreadsheet of its own");
    await choice.click();
    await page.getByRole("option", { name: /The Ringmaster/ }).click();
    const label = "In The Midway, The Big Top, The Ringmaster's Secret, The Ferris Wheel and The Carousel's file";
    await expect(choice).toHaveText(label);
    // A button, not a one-line input: the label wraps, so nothing is hidden.
    expect(await choice.evaluate((node) => node.scrollWidth <= node.clientWidth && node.scrollHeight <= node.clientHeight)).toBe(true);
  });
});
