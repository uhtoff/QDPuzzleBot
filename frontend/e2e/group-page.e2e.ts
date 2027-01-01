// A group's own page on the hunt site, opened and set from its heading on By group.
import type { Page } from "@playwright/test";
import type { FakeApi } from "./fakeApi";
import { expect, openByGroup, test } from "./helpers";

const PAGE = "https://carnival.example/rounds/midway";
const MIDWAY = "The Midway", BIG_TOP = "The Big Top";
const item = (page: Page, name: string) =>
  page.locator(".mantine-Accordion-item").filter({ has: page.locator("button .puzzle-name").getByText(name, { exact: true }) });
const group = (api: FakeApi, name: string) => api.detail.board.find((g) => g.name === name)!;
const box = (page: Page) => page.getByRole("textbox", { name: /'s page on the hunt site$/ });

test("a page set from the heading becomes a link there, then can be removed", async ({ page, api }) => {
  await openByGroup(page);
  const midway = item(page, MIDWAY);
  await expect(midway.getByRole("link", { name: "Group page" })).toHaveCount(0);
  await midway.getByRole("button", { name: "Set group page" }).click();
  await expect(box(page)).toBeFocused();
  await box(page).fill(` ${PAGE} `);
  await box(page).press("Enter");

  await expect(midway.getByRole("link", { name: "Group page" })).toHaveAttribute("href", PAGE);
  await expect(box(page)).toHaveCount(0);
  await midway.getByRole("button", { name: "Change group page" }).click();
  await expect(box(page)).toHaveValue(PAGE);
  await page.getByRole("button", { name: "Remove link" }).click();
  await expect(midway.getByRole("link", { name: "Group page" })).toHaveCount(0);

  const path = `/api/groups/${group(api, MIDWAY).tag_group_id}/link`;
  expect(api.mutations()).toEqual([
    { method: "POST", path, body: { url: PAGE, expected_url: "" } },
    { method: "POST", path, body: { unlink: true, expected_url: PAGE } },
  ]);
});

test("taking another group's page is asked about, and moves it", async ({ page, api }) => {
  group(api, BIG_TOP).page_url = PAGE;
  await openByGroup(page);
  await item(page, MIDWAY).getByRole("button", { name: "Set group page" }).click();
  await box(page).fill(PAGE);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(`That page is already linked to ${BIG_TOP}. Move it here?`)).toBeVisible();
  expect(group(api, BIG_TOP).page_url).toBe(PAGE);

  await page.getByRole("button", { name: "Move it here" }).click();
  await expect(item(page, MIDWAY).getByRole("link", { name: "Group page" })).toBeVisible();
  await expect(item(page, BIG_TOP).getByRole("link", { name: "Group page" })).toHaveCount(0);
});

test("a refused address says why and stays to be mended", async ({ page }) => {
  await openByGroup(page);
  await item(page, MIDWAY).getByRole("button", { name: "Set group page" }).click();
  await box(page).fill("carnival.example/midway");
  await box(page).press("Enter");
  await expect(page.getByText("It should start with https://")).toBeVisible();
  await expect(box(page)).toHaveValue("carnival.example/midway");
});

test("a phone's heading has the link, without the button that changes it @phone", async ({ page, api }) => {
  group(api, MIDWAY).page_url = PAGE;
  await openByGroup(page);
  await expect(item(page, MIDWAY).getByRole("link", { name: "Group page" })).toBeVisible();
  await expect(page.getByRole("button", { name: /group page$/ })).toHaveCount(0);
});
