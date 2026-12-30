// Sorting given answers onto minis: opening the dialog, and every tap the pure module
// (src/lib/givenMatching.ts, givenTap) decides. Each test checks the screen and the exact
// requests sent.
import { FORTUNE, ID, MOON, SWORD, TOWER, WHEEL, type FakeApi } from "./fakeApi";
import {
  answerRow, badge, expect, expectPanelOpen, hint, menuButton, miniCell, miniRow, onCell, openBoard, openDrawer, openPanel,
  pressed, setFilter, test, toasts,
} from "./helpers";

const placement = (answer: string) => `/api/puzzles/${FORTUNE}/given/${ID[answer]}/placement`;
/** Wait until exactly these mutations have been sent, in order. */
const sentExactly = (api: FakeApi, expected: { method: string; path: string; body: unknown }[]) =>
  expect.poll(() => api.mutations()).toEqual(expected);
const post = (path: string, body: unknown) => ({ method: "POST", path, body });

test.describe("A. opening", () => {
  test("the drawer's button opens the dialog on the Unplaced filter", async ({ page, api }) => {
    await openBoard(page);
    await openDrawer(page, "Fortune Teller's Cards");
    await page.getByRole("button", { name: "Sort onto minis" }).click();
    await expect(page.getByRole("dialog", { name: "Matching: Fortune Teller's Cards", exact: true })).toBeVisible();
    await expect(page.getByRole("checkbox", { name: "Unplaced" })).toBeChecked();
    await expect(page.getByRole("checkbox", { name: "All" })).not.toBeChecked();
    await expect(badge(page, "Still needed")).toHaveText("Still needed 4");
    await expect(badge(page, "Unplaced")).toHaveText("Unplaced 5");
    for (const a of ["SEVEN SWORDS", "LANTERN", "STAFF OF THE HERMIT", "SPOKE", "WISHING WELL"]) await expect(answerRow(page, a)).toBeVisible();
    await expect(answerRow(page, "CHARIOT")).toHaveCount(0);
    await expect(hint(page)).toHaveText("Tap an answer, then a mini. Or tap a mini to fill it.");
    expect(api.mutations()).toEqual([]);
  });

  test("a puzzle with given answers and no minis has the hint and no button", async ({ page, api }) => {
    expect(api.puzzle(SWORD).given_answers?.length).toBe(1);
    await openBoard(page);
    await openDrawer(page, "Sword Swallower");
    await expect(page.getByText("Add minis to sort these onto.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Sort onto minis" })).toHaveCount(0);
  });

  test("a mini's own drawer has no given answers section", async ({ page }) => {
    await openBoard(page);
    await page.locator("tr", { hasText: "Fortune Teller's Cards" }).first().click(); // shows its minis on the board
    // The minis are listed inside the parent's row: the nearest element around the name that holds a Notes button.
    await page.getByText("The Moon", { exact: true }).locator("xpath=ancestor::*[.//*[@aria-label='Notes']][1]").getByLabel("Notes").click();
    const d = page.getByRole("dialog", { name: "The Moon" });
    await expect(d.getByText("Fortune Teller's Cards").first()).toBeVisible(); // the breadcrumb: it is the mini's drawer
    await expect(page.getByRole("button", { name: "Sort onto minis" })).toHaveCount(0);
    await expect(page.getByText(/^Given answers/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Add given answers" })).toHaveCount(0);
  });
});

test("B. place: an answer, then a mini, sends one add", async ({ page, api }) => {
  await openPanel(page);
  await answerRow(page, "SEVEN SWORDS").click();
  await expect(answerRow(page, "SEVEN SWORDS")).toHaveAttribute("aria-pressed", "true");
  await expect(hint(page)).toHaveText("Now tap a mini for SEVEN SWORDS.");
  await miniRow(page, "The Wheel").click();
  await sentExactly(api, [post(placement("SEVEN SWORDS"), { mini_id: WHEEL, mode: "add" })]);
  await expect(answerRow(page, "SEVEN SWORDS")).toHaveCount(0); // placed: Unplaced hides it
  await expect(badge(page, "Unplaced")).toHaveText("Unplaced 4");
  await expect(miniCell(page, "The Wheel", "assigned")).toHaveText("3");
  await setFilter(page, "All");
  await expect(onCell(page, "SEVEN SWORDS")).toHaveText("The Wheel");
  await expect(pressed(page)).toHaveCount(0);
  expect(api.given(ID["SEVEN SWORDS"])?.placed_on).toEqual([WHEEL]);
  expect(api.boardPushes).toBe(1); // the server's echo of the page's own write, refetched: no change
});

test.describe("C. deselect and reselect", () => {
  test("the same answer twice deselects and sends nothing", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "LANTERN").click();
    await expect(answerRow(page, "LANTERN")).toHaveAttribute("aria-pressed", "true");
    await answerRow(page, "LANTERN").click();
    await expect(answerRow(page, "LANTERN")).toHaveAttribute("aria-pressed", "false");
    await expect(pressed(page)).toHaveCount(0);
    await expect(hint(page)).toHaveText("Tap an answer, then a mini. Or tap a mini to fill it.");
    expect(api.mutations()).toEqual([]);
  });

  test("answer A then answer B selects B", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "LANTERN").click();
    await answerRow(page, "SPOKE").click();
    await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
    await expect(answerRow(page, "LANTERN")).toHaveAttribute("aria-pressed", "false");
    await expect(pressed(page)).toHaveCount(1);
    await expect(hint(page)).toHaveText("Now tap a mini for SPOKE.");
    expect(api.mutations()).toEqual([]);
  });
});

test("D. move: an answer on one mini, then another mini, sends only", async ({ page, api }) => {
  await openPanel(page);
  await setFilter(page, "All");
  await answerRow(page, "NORTH").click();
  await miniRow(page, "The Hermit").click();
  await sentExactly(api, [post(placement("NORTH"), { mini_id: 315, mode: "only" })]);
  await expect(onCell(page, "NORTH")).toHaveText("The Hermit");
  await expect(miniCell(page, "The Star", "assigned")).toHaveText("1");
  await expect(miniCell(page, "The Hermit", "assigned")).toHaveText("2");
});

test.describe("E. the row menu", () => {
  test("⋯ opens the menu without selecting the row", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    await menuButton(page, "CRESCENT").click();
    await expect(page.getByRole("menu")).toBeVisible();
    for (const item of ["Also on…", "Take off The Moon", "Edit", "Remove"]) {
      await expect(page.getByRole("menuitem", { name: item, exact: true })).toBeVisible();
    }
    await expect(pressed(page)).toHaveCount(0);
    await expect(hint(page)).toHaveText("Tap an answer, then a mini. Or tap a mini to fill it.");
    expect(api.mutations()).toEqual([]);
  });

  test("Also on… adds a mini; On lists both in mini order", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    await menuButton(page, "FORTUNE").click();
    await page.getByRole("menuitem", { name: "Also on…" }).click();
    const list = page.getByRole("dialog", { name: "Also put FORTUNE on" });
    await expect(list).toBeVisible();
    await expect(list.getByRole("button", { name: /The Wheel/ })).toHaveCount(0); // already on it
    await list.getByRole("button", { name: /The Moon/ }).click();
    await sentExactly(api, [post(placement("FORTUNE"), { mini_id: MOON, mode: "add" })]);
    await expect(list).toBeHidden();
    await expect(onCell(page, "FORTUNE")).toHaveText("The Moon, The Wheel");
    await expect(pressed(page)).toHaveCount(0);
  });

  test("Take off <mini> sends remove", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    await menuButton(page, "LIGHTNING").click();
    await page.getByRole("menuitem", { name: "Take off The Tower" }).click();
    await sentExactly(api, [post(placement("LIGHTNING"), { mini_id: TOWER, mode: "remove" })]);
    await expect(onCell(page, "LIGHTNING")).toHaveText("The Star");
    await expect(miniCell(page, "The Tower", "assigned")).toHaveText("2");
  });

  test("the menu works from the keyboard, and Enter on ⋯ does not select the row", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    await menuButton(page, "TIDE").focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("menu")).toBeVisible();
    await expect(pressed(page)).toHaveCount(0);
    // Items: Also on…, Take off The Moon, Take off The Wheel, Edit, Remove. The first ArrowDown
    // reaches the first item.
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("menuitem", { name: "Also on…" })).toBeFocused();
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("menuitem", { name: "Take off The Moon" })).toBeFocused();
    await page.keyboard.press("Enter");
    await sentExactly(api, [post(placement("TIDE"), { mini_id: MOON, mode: "remove" })]);
    await expect(onCell(page, "TIDE")).toHaveText("The Wheel");
    await expect(pressed(page)).toHaveCount(0);
  });
});

test("F. fill mode: a mini, then answers to add and take off", async ({ page, api }) => {
  await openPanel(page);
  await setFilter(page, "All");
  await miniRow(page, "The Hermit").click();
  await expect(miniRow(page, "The Hermit")).toHaveAttribute("aria-pressed", "true");
  const bar = page.getByText(/^Filling The Hermit — tap each answer that belongs to it$/);
  await expect(bar).toBeVisible();
  await expect(hint(page)).toHaveText("Filling The Hermit: tap answers to add or take off.");
  await answerRow(page, "SPOKE").click();
  await answerRow(page, "LANTERN").click();
  await sentExactly(api, [
    post(placement("SPOKE"), { mini_id: 315, mode: "add" }),
    post(placement("LANTERN"), { mini_id: 315, mode: "add" }),
  ]);
  await expect(bar).toBeVisible(); // the selection stays
  await expect(onCell(page, "SPOKE")).toHaveText("The Hermit");
  await answerRow(page, "CANDLE").click(); // already on it
  await expect.poll(() => api.mutations().at(-1)).toEqual(post(placement("CANDLE"), { mini_id: 315, mode: "remove" }));
  await expect(onCell(page, "CANDLE")).toHaveText("");
  await page.getByRole("button", { name: "Done" }).click();
  await expect(bar).toBeHidden();
  await expect(pressed(page)).toHaveCount(0);
  // Tapping the same mini again also ends it.
  await miniRow(page, "The Moon").click();
  await expect(page.getByText(/^Filling The Moon — /)).toBeVisible();
  await miniRow(page, "The Moon").click();
  await expect(page.getByText(/^Filling The Moon — /)).toBeHidden();
  await expect(pressed(page)).toHaveCount(0);
  expect(api.mutations()).toHaveLength(3);
});

test.describe("G. feeds nothing and back to unplaced", () => {
  test("Feeds nothing flags the selected answer", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "SPOKE").click();
    await miniRow(page, "Feeds nothing").click();
    await sentExactly(api, [post(`/api/puzzles/${FORTUNE}/given/${ID.SPOKE}/feeds_nothing`, { on: true })]);
    await setFilter(page, "Feeds nothing");
    await expect(onCell(page, "SPOKE")).toHaveText("Feeds nothing");
    await expect(miniCell(page, "Feeds nothing", "assigned")).toHaveText("2");
  });

  test("Back to unplaced: absent with nothing selected or an unplaced answer; unflags or clears", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    const back = miniRow(page, "Back to unplaced");
    await expect(miniRow(page, "Feeds nothing")).toBeVisible();
    await expect(back).toHaveCount(0);
    await answerRow(page, "SPOKE").click(); // unplaced
    await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
    await expect(back).toHaveCount(0);
    await answerRow(page, "HOURGLASS").click(); // flagged
    await expect(back).toBeVisible();
    await back.click();
    await sentExactly(api, [post(`/api/puzzles/${FORTUNE}/given/${ID.HOURGLASS}/feeds_nothing`, { on: false })]);
    await expect(onCell(page, "HOURGLASS")).toHaveText("");
    await answerRow(page, "LIGHTNING").click(); // placed on two
    await expect(back).toBeVisible();
    await back.click();
    await expect.poll(() => api.mutations().at(-1)).toEqual(post(placement("LIGHTNING"), { mode: "clear" }));
    await expect(onCell(page, "LIGHTNING")).toHaveText("");
    await expect(back).toHaveCount(0);
    expect(api.mutations()).toHaveLength(2);
  });
});

test.describe("H. expected count", () => {
  const expectPath = (mini: number) => `/api/puzzles/${mini}/given_expected`;
  const BAD = "Enter a number from 1 to 200, a number followed by ? for a guess, or leave empty.";

  test("4, 4? and empty are saved", async ({ page, api }) => {
    await openPanel(page);
    await miniCell(page, "The Wheel", "expect").getByRole("button", { name: "–" }).click();
    const box = page.getByRole("textbox", { name: "Expected given answers" });
    await expect(box).toBeFocused();
    await box.fill("4");
    await box.press("Enter");
    await sentExactly(api, [post(expectPath(WHEEL), { count: 4, guess: false })]);
    await expect(miniCell(page, "The Wheel", "expect")).toHaveText("4");
    await expect(miniCell(page, "The Wheel", "need")).toHaveText("2"); // FORTUNE and TIDE on it
    await expect(badge(page, "Still needed")).toHaveText("Still needed 6");

    await miniCell(page, "The Wheel", "expect").getByRole("button").click();
    await box.fill("4?");
    await box.press("Enter");
    await expect.poll(() => api.mutations().at(-1)).toEqual(post(expectPath(WHEEL), { count: 4, guess: true }));
    await expect(miniCell(page, "The Wheel", "expect")).toHaveText("4?");
    await expect(miniCell(page, "The Wheel", "need")).toHaveText("2?");

    await miniCell(page, "The Wheel", "expect").getByRole("button").click();
    await box.fill("");
    await box.press("Enter");
    await expect.poll(() => api.mutations().at(-1)).toEqual(post(expectPath(WHEEL), { count: null, guess: false }));
    await expect(miniCell(page, "The Wheel", "expect")).toHaveText("–");
    await expect(miniCell(page, "The Wheel", "need")).toHaveText("");
    expect(api.mutations()).toHaveLength(3);
  });

  for (const bad of ["0", "201", "abc"]) {
    test(`${bad} is refused with a red toast and nothing sent`, async ({ page, api }) => {
      await openPanel(page);
      await miniCell(page, "The Star", "expect").getByRole("button", { name: "4" }).click();
      const box = page.getByRole("textbox", { name: "Expected given answers" });
      await box.fill(bad);
      await box.press("Enter");
      await expect(toasts(page)).toHaveText(BAD);
      await expect(toasts(page)).toHaveAttribute("style", /--notification-color: var\(--mantine-color-red/);
      await expect(box).toHaveCount(0);
      await expect(miniCell(page, "The Star", "expect")).toHaveText("4");
      expect(api.mutations()).toEqual([]);
    });
  }

  test("Escape in the box cancels and sends nothing", async ({ page, api }) => {
    await openPanel(page);
    await miniCell(page, "The Star", "expect").getByRole("button", { name: "4" }).click();
    const box = page.getByRole("textbox", { name: "Expected given answers" });
    await box.fill("9");
    await box.press("Escape");
    await expect(box).toHaveCount(0);
    await expect(miniCell(page, "The Star", "expect")).toHaveText("4");
    await expectPanelOpen(page); // still open once any exit transition is over, not merely fading
    expect(api.mutations()).toEqual([]);
  });
});

test.describe("K. edit and remove from the row menu", () => {
  test("Edit sends the new text", async ({ page, api }) => {
    await openPanel(page);
    await menuButton(page, "SPOKE").click();
    await page.getByRole("menuitem", { name: "Edit" }).click();
    const dlg = page.getByRole("dialog", { name: "Edit given answer" });
    await dlg.getByRole("textbox", { name: "Given answer" }).fill("SPOKES");
    await dlg.getByRole("button", { name: "Change" }).click();
    await sentExactly(api, [{ method: "PATCH", path: `/api/puzzles/${FORTUNE}/given/${ID.SPOKE}`, body: { answer: "SPOKES", confirm_duplicate: false } }]);
    await expect(dlg).toBeHidden();
    await expect(answerRow(page, "SPOKES")).toBeVisible();
  });

  test("editing to another answer's text asks; Change sends confirm_duplicate", async ({ page, api }) => {
    await openPanel(page);
    await menuButton(page, "SPOKE").click();
    await page.getByRole("menuitem", { name: "Edit" }).click();
    const dlg = page.getByRole("dialog", { name: "Edit given answer" });
    await dlg.getByRole("textbox", { name: "Given answer" }).fill("lantern");
    await dlg.getByRole("button", { name: "Change" }).click();
    await expect(dlg.getByText("Another given answer is already LANTERN. Change it anyway?")).toBeVisible();
    expect(api.mutations()).toEqual([]);
    await dlg.getByRole("button", { name: "Change" }).click();
    await sentExactly(api, [{ method: "PATCH", path: `/api/puzzles/${FORTUNE}/given/${ID.SPOKE}`, body: { answer: "lantern", confirm_duplicate: true } }]);
    await expect(dlg).toBeHidden();
    await expect(answerRow(page, "LANTERN")).toHaveCount(2);
  });

  test("Remove deletes the answer", async ({ page, api }) => {
    await openPanel(page);
    await menuButton(page, "SPOKE").click();
    await page.getByRole("menuitem", { name: "Remove" }).click();
    await sentExactly(api, [{ method: "DELETE", path: `/api/puzzles/${FORTUNE}/given/${ID.SPOKE}`, body: null }]);
    await expect(answerRow(page, "SPOKE")).toHaveCount(0);
    await expect(badge(page, "Unplaced")).toHaveText("Unplaced 4");
  });
});

test("keyboard: Enter and Space on rows do what a tap does", async ({ page, api }) => {
  await openPanel(page);
  await answerRow(page, "SPOKE").focus();
  await page.keyboard.press("Enter");
  await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Enter");
  await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "false");
  const scrolled = await page.evaluate(() => window.scrollY);
  await page.keyboard.press(" ");
  await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => window.scrollY)).toBe(scrolled);
  await page.keyboard.press(" ");
  await miniRow(page, "The Wheel").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/^Filling The Wheel — /)).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/^Filling The Wheel — /)).toBeHidden();
  // Enter in an Expect box saves; it does not also tap the mini's row.
  await miniCell(page, "The Wheel", "expect").getByRole("button").click();
  await page.getByRole("textbox", { name: "Expected given answers" }).fill("2");
  await page.keyboard.press("Enter");
  await expect(miniCell(page, "The Wheel", "expect")).toHaveText("2");
  await expect(pressed(page)).toHaveCount(0);
  await expect.poll(() => api.mutations()).toEqual([post("/api/puzzles/314/given_expected", { count: 2, guess: false })]);
});

test("a mini's answers come first while it is selected, and stay put when tapped", async ({ page }) => {
  await openPanel(page);
  await setFilter(page, "All");
  const table = page.getByTestId("given-answers-table");
  const names = () => table.locator("tbody tr td:first-child").allInnerTexts();
  const before = await names();
  const on = ["TIDE", "FORTUNE"]; // The Wheel's, in the list's order
  expect(before.slice(0, 2)).not.toEqual(on);

  await miniRow(page, "The Wheel").click();
  const pinned = [...on, ...before.filter((n) => !on.includes(n))];
  await expect.poll(names).toEqual(pinned);
  await answerRow(page, "TIDE").click();
  await expect(onCell(page, "TIDE")).toHaveText("The Moon");
  expect(await names()).toEqual(pinned);

  await miniRow(page, "The Wheel").click(); // done: back to the list's order
  await expect.poll(names).toEqual(before);
});

test("the answers' headings sort, reverse, then go back to the list's order", async ({ page }) => {
  await openPanel(page);
  await setFilter(page, "All");
  const table = page.getByTestId("given-answers-table");
  const lens = async () => (await table.locator("tbody tr td:nth-child(2)").allInnerTexts()).map(Number);
  const before = await lens();
  const up = [...before].sort((a, b) => a - b);
  expect(before).not.toEqual(up);
  const len = table.getByRole("columnheader", { name: /^Len/ });
  await len.click();
  await expect(len).toHaveText("Len ▲");
  expect(await lens()).toEqual(up);
  await len.click();
  await expect(len).toHaveText("Len ▼");
  expect(await lens()).toEqual([...up].reverse());
  await len.click();
  await expect(len).toHaveText("Len");
  expect(await lens()).toEqual(before);
});
