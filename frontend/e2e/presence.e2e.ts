// Presence from the dashboard: an open puzzle drawer claims its puzzle's text channel on the
// shared activity socket, only while the tab is in front, and again after a reconnect.
import type { Page } from "@playwright/test";
import { DUCK_POND } from "./fakeApi";
import { expect, openBoard, openDrawer, test } from "./helpers";

const DUCK_CHANNEL = String(900000000000000000 + DUCK_POND); // as the fixture builds it

async function setVisibility(page: Page, state: "visible" | "hidden") {
  await page.evaluate((st) => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => st });
    document.dispatchEvent(new Event("visibilitychange"));
  }, state);
}

test("an open drawer claims its puzzle; closing, hiding and reconnecting follow", async ({ page, api }) => {
  await openBoard(page);
  await expect.poll(() => api.socketsOpened).toBe(1);
  expect(api.presenceFrames).toEqual([]); // nothing open, nothing sent

  await openDrawer(page, "Duck Pond");
  await expect.poll(() => api.presenceFrames.at(-1)).toEqual([DUCK_CHANNEL]);

  await setVisibility(page, "hidden");
  await expect.poll(() => api.presenceFrames.at(-1)).toEqual([]);
  await setVisibility(page, "visible");
  await expect.poll(() => api.presenceFrames.at(-1)).toEqual([DUCK_CHANNEL]);

  // A new connection starts empty on the server: the claim is sent again.
  const before = api.presenceFrames.length;
  await api.dropActivitySocket();
  await expect.poll(() => api.socketsOpened, { timeout: 15_000 }).toBe(2);
  await expect.poll(() => api.presenceFrames.length).toBe(before + 1);
  expect(api.presenceFrames.at(-1)).toEqual([DUCK_CHANNEL]);

  await page.keyboard.press("Escape");
  await expect.poll(() => api.presenceFrames.at(-1)).toEqual([]);
});
