// The Hunt admin page and the Change role dialog, against a fake that records
// what is sent. The real server's refusals are covered by the Python tests.
import type { Page } from "@playwright/test";
import { buildFixtures } from "../../ops/guide-screenshots/fixtures.mjs";
import { ORIGIN } from "./fakeApi";
import { expect, test } from "./helpers";

const HUNT = {
  uid: "U1", name: "Holiday Hoopla", server: "Quarantine Decrypters", is_gated: true,
  role_name: "Wrong Team", puzzle_count: 7, archived: false, is_team_hunt: false,
};
const ROLES = [
  { id: "900000000000000001", name: "Wrong Team", members: 1 },
  { id: "900000000000000002", name: "Right Team", members: 4 },
];

async function openHuntAdmin(page: Page, posted = true, hunt: typeof HUNT | (typeof HUNT)[] = HUNT) {
  const sent: { method: string; path: string; body: unknown }[] = [];
  const hunts = Array.isArray(hunt) ? hunt : [hunt];
  await page.route(`${ORIGIN}/api/admin/**`, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === "GET") {
      return route.fulfill({ json: path.endsWith("/roles") ? { roles: ROLES } : { hunts } });
    }
    sent.push({ method: request.method(), path, body: request.postDataJSON() });
    return route.fulfill({ json: { ok: true, failed_count: 0, posted } });
  });
  await page.goto(`${ORIGIN}/admin/hunts`);
  await expect(page.getByRole("cell", { name: "Holiday Hoopla" }).first()).toBeVisible();
  return sent;
}

test.describe("Hunt admin", () => {
  test("the buttons line up whether a hunt is archived or not", async ({ page }) => {
    await openHuntAdmin(page, true, [HUNT, { ...HUNT, uid: "U2", archived: true }]);
    const left = async (name: string, nth: number) =>
      (await page.getByRole("button", { name, exact: true }).nth(nth).boundingBox())!.x;
    expect(await left("Change role", 0)).toBe(await left("Change role", 1));
    expect(await left("Archive", 0)).toBe(await left("Unarchive", 0));
    // Wide enough for the longer word: nothing is cut off.
    const label = page.getByRole("button", { name: "Unarchive" }).locator(".mantine-Button-label");
    expect(await label.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
  });

  test("changing a role sends the picked role's id", async ({ page }) => {
    const sent = await openHuntAdmin(page);
    await page.getByRole("button", { name: "Change role" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText("You are not added to the new role.");
    await dialog.getByRole("textbox", { name: "New team role" }).click();
    await page.getByRole("option", { name: "Right Team (4 members)" }).click();
    await dialog.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText('Holiday Hoopla is now gated to "Right Team".')).toBeVisible();
    await expect(page.getByText("This wasn't posted")).toHaveCount(0);
    expect(sent).toEqual([
      { method: "POST", path: "/api/admin/hunts/U1/role", body: { role_id: "900000000000000002" } },
    ]);
  });

  test("a change that could not be posted to the bot channel says so", async ({ page }) => {
    await openHuntAdmin(page, false);
    await page.getByRole("button", { name: "Change role" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox", { name: "New team role" }).click();
    await page.getByRole("option", { name: "Right Team (4 members)" }).click();
    await dialog.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText('Holiday Hoopla is now gated to "Right Team".')).toBeVisible();
    await expect(page.getByText("This wasn't posted to the server's bot channel.")).toBeVisible();
  });

  test("an archived hunt's role can't be changed", async ({ page }) => {
    const sent = await openHuntAdmin(page, true, { ...HUNT, archived: true });
    await page.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText("The hunt is archived. Unarchive it first.")).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(sent).toEqual([]);
  });

  test("delete waits for the hunt's name", async ({ page }) => {
    const sent = await openHuntAdmin(page);
    await page.getByRole("button", { name: "Delete", exact: true }).click();
    const dialog = page.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Delete permanently" });
    await expect(confirm).toBeDisabled();
    await dialog.getByRole("textbox").fill("Holiday Hoopla");
    await confirm.click();
    await expect(page.getByText("Holiday Hoopla deleted.")).toBeVisible();
    expect(sent).toEqual([
      { method: "DELETE", path: "/api/admin/hunts/U1", body: { confirm_name: "Holiday Hoopla" } },
    ]);
  });

  // Routes added here win over the fake's own, so these answer as the server would.
  async function signIn(page: Page, isRoot: boolean, adminSomewhere: boolean) {
    const fx = buildFixtures();
    await page.route(`${ORIGIN}/api/auth/me`, (route) =>
      route.fulfill({ json: { authenticated: true, user: { ...fx.me, is_root: isRoot } } }));
    await page.route(`${ORIGIN}/api/guilds?admin=1`, (route) =>
      route.fulfill({ json: { guilds: adminSomewhere ? fx.guilds : [] } }));
  }
  const openMenu = async (page: Page) => {
    await page.locator("header").getByRole("button").last().click();
    await expect(page.getByRole("menuitem", { name: "Log out" })).toBeVisible();
  };
  const item = (page: Page, name: string) => page.getByRole("menuitem", { name, exact: true });

  test("a server admin gets the page from the menu, but not Load", async ({ page }) => {
    await signIn(page, false, true);
    await openHuntAdmin(page);
    await expect(page.getByText("Every hunt on the servers you are an admin on")).toBeVisible();
    await page.goto(ORIGIN);
    await openMenu(page);
    await expect(item(page, "Load")).toHaveCount(0);
    await item(page, "Hunt admin").click();
    await expect(page).toHaveURL(`${ORIGIN}/admin/hunts`);
    await expect(page.getByRole("heading", { name: "Hunt admin" })).toBeVisible();
    await openMenu(page);
    await item(page, "Organiser").click();
    await openMenu(page);
    await expect(item(page, "Hunt admin")).toHaveCount(0);
  });

  test("root gets both, and is told it is every server", async ({ page }) => {
    await signIn(page, true, false);
    await openHuntAdmin(page);
    await expect(page.getByText("Every hunt on every server.")).toBeVisible();
    await openMenu(page);
    await expect(item(page, "Load")).toBeVisible();
    await expect(item(page, "Hunt admin")).toBeVisible();
  });

  test("someone who is neither has no menu item", async ({ page }) => {
    await signIn(page, false, false);
    await page.goto(ORIGIN);
    await openMenu(page);
    await expect(item(page, "Hunt admin")).toHaveCount(0);
  });
});
