// Failures (L), overlapping requests (M), another solver's changes (N), the organiser's
// controls (O), switching puzzle (Q) and the hunt's own views (R).
import type { Page } from "@playwright/test";
import { FORTUNE, HERMIT, HUNT_UID, ID, MATCHING_URL, WHEEL } from "./fakeApi";
import {
  answerRow, badge, escape, expect, quiet, hint, matchingDialog, menuButton, miniRow, onCell, openBoard, openDrawer, openPanel,
  pressed, setFilter, test, toasts,
} from "./helpers";

const placement = (answer: string) => `/api/puzzles/${FORTUNE}/given/${ID[answer]}/placement`;
const post = (path: string, body: unknown) => ({ method: "POST", path, body });
const NOTHING = "Tap an answer, then a mini. Or tap a mini to fill it.";
const red = /--notification-color: var\(--mantine-color-red/;
const fillBar = (page: Page, mini: string) => page.getByText(new RegExp(`^Filling ${mini} — `));

test.describe("L. a failed request", () => {
  test("a 500: shown at once, then put back with a red toast", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    const held = api.hold("placement");
    api.failNext("placement", 500);
    await answerRow(page, "SEVEN SWORDS").click();
    await miniRow(page, "The Wheel").click();
    await held.arrived;
    await expect(onCell(page, "SEVEN SWORDS")).toHaveText("The Wheel"); // optimistic
    await expect(badge(page, "Unplaced")).toHaveText("Unplaced 4");
    held.release();
    await expect(onCell(page, "SEVEN SWORDS")).toHaveText("");
    await expect(badge(page, "Unplaced")).toHaveText("Unplaced 5");
    await expect(toasts(page)).toHaveCount(1);
    await expect(toasts(page)).toHaveAttribute("style", red);
    // OBSERVED: a 500 with no error slug reads just "500" (friendlyError's fallback).
    await expect(toasts(page)).toHaveText("500");
    expect(api.mutations()).toEqual([post(placement("SEVEN SWORDS"), { mini_id: WHEEL, mode: "add" })]);
    expect(api.given(ID["SEVEN SWORDS"])?.placed_on).toEqual([]);
  });

  test("a 400 not_placed reads as a sentence", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    api.failNext("placement", 400, { error: "not_placed" });
    await menuButton(page, "CANDLE").click();
    await page.getByRole("menuitem", { name: "Take off The Hermit" }).click();
    await expect(toasts(page)).toHaveText("That answer isn't assigned there.");
    await expect(toasts(page)).toHaveAttribute("style", red);
    await expect(onCell(page, "CANDLE")).toHaveText("The Hermit");
    expect(api.mutations()).toEqual([post(placement("CANDLE"), { mini_id: HERMIT, mode: "remove" })]);
  });
});

test("M. two placements in flight: the first reply's board push leaves the second in place; the board is refetched when both are done", async ({ page, api }) => {
  await openPanel(page);
  await setFilter(page, "All");
  const first = api.hold("placement");
  const second = api.hold("placement");
  await answerRow(page, "SEVEN SWORDS").click();
  await miniRow(page, "The Wheel").click();
  await first.arrived;
  await answerRow(page, "LANTERN").click();
  await miniRow(page, "The Hermit").click();
  await second.arrived;
  await expect(onCell(page, "SEVEN SWORDS")).toHaveText("The Wheel");
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  // The first reply, and the board event the server pushes with it. The page hears the event
  // (it refetches the hunt's evidence) but does not refetch the board, whose server copy has
  // SEVEN SWORDS placed and LANTERN not yet (its request is still held).
  const boardGets = () => api.requests.filter((r) => r.method === "GET" && r.path === `/api/hunts/${HUNT_UID}`).length;
  const pushes = api.boardPushes;
  const gets = boardGets();
  const heard = page.waitForResponse((r) => r.url().includes("/api/evidence?"));
  first.release();
  await heard;
  expect(api.boardPushes).toBe(pushes + 1);
  await quiet(page);
  expect(boardGets()).toBe(gets);
  await expect(onCell(page, "SEVEN SWORDS")).toHaveText("The Wheel");
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  await expect(badge(page, "Unplaced")).toHaveText("Unplaced 3");
  // The second reply: the last write to settle refetches the board, once (its own push comes
  // before the reply, while the write still counts as in flight, and is skipped like the first).
  const refetched = page.waitForResponse((r) => r.url().endsWith(`/api/hunts/${HUNT_UID}`));
  second.release();
  await refetched;
  await quiet(page);
  expect(boardGets()).toBe(gets + 1);
  await expect(onCell(page, "SEVEN SWORDS")).toHaveText("The Wheel");
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  await expect(badge(page, "Unplaced")).toHaveText("Unplaced 3");
  expect(api.mutations()).toEqual([
    post(placement("SEVEN SWORDS"), { mini_id: WHEEL, mode: "add" }),
    post(placement("LANTERN"), { mini_id: HERMIT, mode: "add" }),
  ]);
});

test("M2. a Remove in flight, then a placement: the Remove's reply and push leave the placement shown", async ({ page, api }) => {
  await openPanel(page);
  await setFilter(page, "All");
  const boardGets = () => api.requests.filter((r) => r.method === "GET" && r.path === `/api/hunts/${HUNT_UID}`).length;
  const removal = api.hold("remove");
  const placing = api.hold("placement");
  await menuButton(page, "SPOKE").click();
  await page.getByRole("menuitem", { name: "Remove" }).click();
  await removal.arrived;
  await expect(answerRow(page, "SPOKE")).toHaveCount(0);
  await answerRow(page, "LANTERN").click();
  await miniRow(page, "The Hermit").click();
  await placing.arrived;
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  // The Remove's reply and its board push: neither puts the server's list (LANTERN unplaced)
  // on screen, and the board is not refetched while the placement is still in flight.
  const gets = boardGets();
  const heard = page.waitForResponse((r) => r.url().includes("/api/evidence?"));
  removal.release();
  await heard;
  await quiet(page);
  expect(boardGets()).toBe(gets);
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  await expect(answerRow(page, "SPOKE")).toHaveCount(0);
  const refetched = page.waitForResponse((r) => r.url().endsWith(`/api/hunts/${HUNT_UID}`));
  placing.release();
  await refetched;
  await quiet(page);
  expect(boardGets()).toBe(gets + 1);
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  await expect(answerRow(page, "SPOKE")).toHaveCount(0);
  expect(api.given(ID.LANTERN)?.placed_on).toEqual([HERMIT]);
});

test("M3. the 30 second board poll during a placement leaves the placement shown", async ({ page, api }) => {
  await page.clock.install();
  await openPanel(page);
  await setFilter(page, "All");
  const boardGets = () => api.requests.filter((r) => r.method === "GET" && r.path === `/api/hunts/${HUNT_UID}`).length;
  const placing = api.hold("placement");
  await answerRow(page, "LANTERN").click();
  await miniRow(page, "The Hermit").click();
  await placing.arrived;
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  // The poll fires while the write is held: the server still says LANTERN is unplaced.
  const gets = boardGets();
  const polled = page.waitForResponse((r) => r.url().endsWith(`/api/hunts/${HUNT_UID}`));
  await page.clock.fastForward(31_000);
  await polled;
  expect(boardGets()).toBe(gets + 1);
  expect(api.given(ID.LANTERN)?.placed_on).toEqual([]);
  await quiet(page);
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
  placing.release();
  await expect.poll(() => api.given(ID.LANTERN)?.placed_on).toEqual([HERMIT]);
  await quiet(page);
  await expect(onCell(page, "LANTERN")).toHaveText("The Hermit");
});

test.describe("N. another solver's changes", () => {
  test("the selected answer is deleted: the selection clears, a mini tap starts a fill", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "SPOKE").click();
    await expect(hint(page)).toHaveText("Now tap a mini for SPOKE.");
    await api.fromOutside((a) => a.removeGiven(ID.SPOKE));
    await expect(answerRow(page, "SPOKE")).toHaveCount(0);
    await expect(hint(page)).toHaveText(NOTHING);
    await miniRow(page, "The Wheel").click();
    await expect(fillBar(page, "The Wheel")).toBeVisible();
    expect(api.mutations()).toEqual([]);
  });

  test("the mini being filled is deleted: the Filling bar goes", async ({ page, api }) => {
    await openPanel(page);
    await miniRow(page, "The Wheel").click();
    await expect(fillBar(page, "The Wheel")).toBeVisible();
    await api.fromOutside((a) => a.removeMini(WHEEL));
    await expect(miniRow(page, "The Wheel")).toHaveCount(0);
    await expect(fillBar(page, "The Wheel")).toBeHidden();
    await expect(hint(page)).toHaveText(NOTHING);
    await expect(pressed(page)).toHaveCount(0);
    await answerRow(page, "SPOKE").click(); // an ordinary selection, not a fill of the gone mini
    await expect(hint(page)).toHaveText("Now tap a mini for SPOKE.");
    expect(api.mutations()).toEqual([]);
  });
});

test.describe("O. the organiser's controls", () => {
  const rebuild = post(`/api/puzzles/${FORTUNE}/given_matching/rebuild`, null);

  test("Rebuild tab: done", async ({ page, api }) => {
    await openPanel(page);
    await page.getByRole("button", { name: "Rebuild tab" }).click();
    await expect(toasts(page)).toHaveText("Matching tab rebuilt.");
    expect(api.mutations()).toEqual([rebuild]);
  });

  test("Rebuild tab: problems are listed", async ({ page, api }) => {
    // Each problem is a whole sentence from the server; they are shown one after another.
    api.rebuildReply = { ok: true, problems: ["The table Given_31 was renamed.", "Row 4 is missing."] };
    await openPanel(page);
    await page.getByRole("button", { name: "Rebuild tab" }).click();
    await expect(toasts(page)).toHaveText("The table Given_31 was renamed. Row 4 is missing.");
    expect(api.mutations()).toEqual([rebuild]);
  });

  test("Rebuild tab: ok false is one red toast", async ({ page, api }) => {
    api.rebuildReply = { ok: false };
    await openPanel(page);
    await page.getByRole("button", { name: "Rebuild tab" }).click();
    await expect(toasts(page)).toHaveText("The matching tab could not be rebuilt. Try again.");
    await expect(toasts(page)).toHaveCount(1);
    await expect(toasts(page)).toHaveAttribute("style", red);
    expect(api.mutations()).toEqual([rebuild]);
  });

  test("no Rebuild tab without can_manage; the matching tab link", async ({ page, api }) => {
    api.canManage = false;
    await openPanel(page);
    await expect(page.getByRole("button", { name: "Rebuild tab" })).toHaveCount(0);
    const link = page.getByRole("link", { name: "Open matching tab" });
    await expect(link).toHaveAttribute("href", MATCHING_URL);
    await expect(link).toHaveAttribute("target", "_blank");
  });
});

test("Q. the dialog belongs to its puzzle: switching away and back does not reopen it", async ({ page }) => {
  await openPanel(page);
  // While it is open the dialog covers the drawer: the drawer's own controls cannot be reached.
  // The element on top at the centre of the drawer's Add more button is not that button.
  const covered = await page.getByRole("button", { name: "Add more" }).evaluate((b) => {
    const r = b.getBoundingClientRect();
    const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return top !== null && !b.contains(top);
  });
  expect(covered).toBe(true);
  await escape(page);
  await expect(matchingDialog(page)).toBeHidden();
  // The drawer's Given answers section is there once (it was duplicated on each re-render while
  // it shared a React key with a sibling).
  await expect(page.getByRole("button", { name: "Sort onto minis" })).toHaveCount(1);
  await escape(page); // the drawer, which covers the board's Notes buttons
  await expect(page.getByRole("dialog", { name: "Fortune Teller's Cards", exact: true })).toBeHidden();
  await openDrawer(page, "Sword Swallower");
  await expect(page.getByRole("dialog", { name: "Sword Swallower", exact: true })).toBeVisible();
  await escape(page);
  await expect(page.getByRole("dialog", { name: "Sword Swallower", exact: true })).toBeHidden();
  await openDrawer(page, "Fortune Teller's Cards");
  await expect(page.getByRole("dialog", { name: "Fortune Teller's Cards", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sort onto minis" })).toBeVisible();
  await expect(matchingDialog(page)).toHaveCount(0);
});

test.describe("R. the hunt's own views are unaffected", () => {
  const given = ["SEVEN SWORDS", "CHARIOT", "LANTERN", "WISHING WELL"];
  const views = async (page: Page, matchingOpen: "0" | "1") => {
    await page.addInitScript((v) => { try { localStorage.setItem("puzzbot.matchingOpen", v); } catch { /* none */ } }, matchingOpen);
    await openBoard(page);
    await page.getByText("Arrange", { exact: true }).first().click(); // the view switcher
  };

  test("the Arrange board", async ({ page }) => {
    await views(page, "0");
    // It rendered: the Sideshow Alley column holds its puzzles' cards.
    await expect(page.getByText("Sideshow Alley", { exact: true }).filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText("Fortune Teller's Cards", { exact: true }).filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText("The Bearded Cipher", { exact: true }).filter({ visible: true }).first()).toBeVisible();
    for (const a of given) await expect(page.getByText(a, { exact: true })).toHaveCount(0);
  });

  test("the Matching view", async ({ page }) => {
    await views(page, "1");
    await page.getByText("All", { exact: true }).first().click();
    await expect(page.getByText("SPOTLIGHT", { exact: true }).filter({ visible: true }).first()).toBeVisible(); // an ordinary answer is listed
    for (const a of given) await expect(page.getByText(a, { exact: true })).toHaveCount(0);
  });
});
