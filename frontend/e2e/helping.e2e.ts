// Root's Helping page and the Change role dialog, against a fake that records
// what is sent. The real server's refusals are covered by the Python tests.
import type { Page } from "@playwright/test";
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

async function openHelping(page: Page, posted = true, hunt = HUNT) {
  const sent: { method: string; path: string; body: unknown }[] = [];
  await page.route(`${ORIGIN}/api/root/**`, async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === "GET") {
      return route.fulfill({ json: path.endsWith("/roles") ? { roles: ROLES } : { hunts: [hunt] } });
    }
    sent.push({ method: request.method(), path, body: request.postDataJSON() });
    return route.fulfill({ json: { ok: true, failed_count: 0, posted } });
  });
  await page.goto(`${ORIGIN}/root/hunts`);
  await expect(page.getByRole("cell", { name: "Holiday Hoopla" })).toBeVisible();
  return sent;
}

test.describe("Helping", () => {
  test("changing a role sends the picked role's id", async ({ page }) => {
    const sent = await openHelping(page);
    await page.getByRole("button", { name: "Change role" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toContainText("You are not added to the new role.");
    await dialog.getByRole("textbox", { name: "New team role" }).click();
    await page.getByRole("option", { name: "Right Team (4 members)" }).click();
    await dialog.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText('Holiday Hoopla is now gated to "Right Team".')).toBeVisible();
    await expect(page.getByText("This wasn't posted")).toHaveCount(0);
    expect(sent).toEqual([
      { method: "POST", path: "/api/root/hunts/U1/role", body: { role_id: "900000000000000002" } },
    ]);
  });

  test("a change that could not be posted to the bot channel says so", async ({ page }) => {
    await openHelping(page, false);
    await page.getByRole("button", { name: "Change role" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox", { name: "New team role" }).click();
    await page.getByRole("option", { name: "Right Team (4 members)" }).click();
    await dialog.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText('Holiday Hoopla is now gated to "Right Team".')).toBeVisible();
    await expect(page.getByText("This wasn't posted to the server's bot channel.")).toBeVisible();
  });

  test("an archived hunt's role can't be changed", async ({ page }) => {
    const sent = await openHelping(page, true, { ...HUNT, archived: true });
    await page.getByRole("button", { name: "Change role" }).click();
    await expect(page.getByText("The hunt is archived. Unarchive it first.")).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(sent).toEqual([]);
  });

  test("delete waits for the hunt's name", async ({ page }) => {
    const sent = await openHelping(page);
    await page.getByRole("button", { name: "Delete", exact: true }).click();
    const dialog = page.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Delete permanently" });
    await expect(confirm).toBeDisabled();
    await dialog.getByRole("textbox").fill("Holiday Hoopla");
    await confirm.click();
    await expect(page.getByText("Holiday Hoopla deleted.")).toBeVisible();
    expect(sent).toEqual([
      { method: "DELETE", path: "/api/root/hunts/U1", body: { confirm_name: "Holiday Hoopla" } },
    ]);
  });
});
