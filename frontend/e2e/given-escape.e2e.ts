// The over-fill question (I) and Escape layering (J): one Escape closes one thing, inner first,
// then the selection, then the dialog, then the drawer.
import type { Page } from "@playwright/test";
import { FORTUNE, ID, MOON, TOWER, WHEEL } from "./fakeApi";
import {
  answerRow, escape, expect, hint, matchingDialog, menuButton, miniCell, miniRow, onCell, openPanel, pressed, setFilter, test,
} from "./helpers";

const placement = (answer: string) => `/api/puzzles/${FORTUNE}/given/${ID[answer]}/placement`;
const post = (path: string, body: unknown) => ({ method: "POST", path, body });
const question = (page: Page) => page.getByRole("dialog", { name: "Over the expected count" });
const drawerOf = (page: Page) => page.getByRole("dialog", { name: "Fortune Teller's Cards", exact: true });
// OBSERVED: Mantine's close (X) button in a Modal header has no accessible name, so it is found
// as the dialog's first button.
const closeX = (dialog: ReturnType<typeof question>) => dialog.getByRole("button").first();
const NOTHING = "Tap an answer, then a mini. Or tap a mini to fill it.";

test.describe("I. the over-fill question", () => {
  const ask = async (page: Page) => {
    await answerRow(page, "SEVEN SWORDS").click();
    await miniRow(page, "The Tower").click(); // 3 confirmed, 3 on it
    await expect(question(page)).toBeVisible();
  };
  const unchanged = async (page: Page) => {
    await expect(question(page)).toBeHidden();
    await expect(matchingDialog(page)).toBeVisible();
    await expect(answerRow(page, "SEVEN SWORDS")).toBeVisible(); // still unplaced
    await expect(miniCell(page, "The Tower", "assigned")).toHaveText("3");
  };

  test("asks with the exact message; X, Escape and a click outside each send nothing", async ({ page, api }) => {
    await openPanel(page);
    await ask(page);
    await expect(question(page).getByText(
      "The Tower expects 3 given answers and already has 3. Place SEVEN SWORDS there anyway?", { exact: true })).toBeVisible();
    await expect(question(page).getByRole("button", { name: "Place anyway" })).toBeVisible();
    await closeX(question(page)).click();
    await unchanged(page);

    await ask(page);
    await escape(page);
    await unchanged(page);

    await ask(page);
    await page.mouse.click(5, 450); // on the question's overlay, away from both dialogs
    await unchanged(page);
    expect(api.mutations()).toEqual([]);
  });

  test("Place anyway sends the one request", async ({ page, api }) => {
    await openPanel(page);
    await ask(page);
    await question(page).getByRole("button", { name: "Place anyway" }).click();
    await expect.poll(() => api.mutations()).toEqual([post(placement("SEVEN SWORDS"), { mini_id: TOWER, mode: "add" })]);
    await expect(question(page)).toBeHidden();
    await expect(miniCell(page, "The Tower", "assigned")).toHaveText("4");
    await expect(miniCell(page, "The Tower", "need")).toHaveText("1 over");
  });

  test("a guessed count, or none, is not asked about", async ({ page, api }) => {
    api.eachCopy(FORTUNE, (p) => { const m = p.mini_puzzles.find((x) => x.id === MOON)!; m.given_expected = 2; m.given_expected_confirmed = false; });
    await openPanel(page);
    await expect(miniCell(page, "The Moon", "need")).toHaveText("0?"); // full, as a guess
    await answerRow(page, "SEVEN SWORDS").click();
    await miniRow(page, "The Moon").click();
    await expect.poll(() => api.mutations()).toEqual([post(placement("SEVEN SWORDS"), { mini_id: MOON, mode: "add" })]);
    await answerRow(page, "LANTERN").click();
    await miniRow(page, "The Wheel").click(); // no count
    await expect.poll(() => api.mutations()).toHaveLength(2);
    expect(api.mutations()[1]).toEqual(post(placement("LANTERN"), { mini_id: WHEEL, mode: "add" }));
    await expect(question(page)).toHaveCount(0);
    await expect(miniCell(page, "The Moon", "need")).toHaveText("1 over?");
  });

  test("closes by itself when its answer is deleted elsewhere", async ({ page, api }) => {
    await openPanel(page);
    await ask(page);
    await api.fromOutside((a) => a.removeGiven(ID["SEVEN SWORDS"]));
    await expect(question(page)).toBeHidden();
    await expect(answerRow(page, "SEVEN SWORDS")).toHaveCount(0);
    await expect(matchingDialog(page)).toBeVisible();
    expect(api.mutations()).toEqual([]);
  });
});

test("I. a confirmed over-fill never takes off what a teammate placed meanwhile", async ({ page, api }) => {
  await openPanel(page);
  await miniRow(page, "The Tower").click(); // fill mode
  await answerRow(page, "SPOKE").click(); // The Tower is full: the question
  await expect(question(page)).toBeVisible();
  await api.fromOutside((a) => a.placeGiven(ID.SPOKE, [TOWER]));
  await expect(miniCell(page, "The Tower", "assigned")).toHaveText("4");
  await question(page).getByRole("button", { name: "Place anyway" }).click();
  await expect(page.getByRole("alert")).toHaveText("Nothing to place: that answer or mini has changed.");
  expect(api.given(ID.SPOKE)?.placed_on).toEqual([TOWER]);
  expect(api.mutations()).toEqual([]);
});

test.describe("J. Escape layering", () => {
  test("(1, 9) selection, then the dialog, then the drawer", async ({ page, api }) => {
    await openPanel(page);
    await answerRow(page, "SPOKE").click();
    await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
    await escape(page);
    await expect(pressed(page)).toHaveCount(0);
    await expect(hint(page)).toHaveText(NOTHING);
    await expect(matchingDialog(page)).toBeVisible();
    await escape(page);
    await expect(matchingDialog(page)).toBeHidden();
    await expect(drawerOf(page)).toBeVisible();
    await escape(page);
    await expect(drawerOf(page)).toBeHidden();
    expect(api.mutations()).toEqual([]);
  });

  test("(2) fill mode: Escape ends it, the dialog stays", async ({ page }) => {
    await openPanel(page);
    await miniRow(page, "The Hermit").click();
    await expect(page.getByText(/^Filling The Hermit — /)).toBeVisible();
    await escape(page);
    await expect(page.getByText(/^Filling The Hermit — /)).toBeHidden();
    await expect(pressed(page)).toHaveCount(0);
    await expect(matchingDialog(page)).toBeVisible();
  });

  test("(3) the ⋯ menu: Escape closes only the menu", async ({ page }) => {
    await openPanel(page);
    await menuButton(page, "SPOKE").click();
    await expect(page.getByRole("menu")).toBeVisible();
    await escape(page);
    await expect(page.getByRole("menu")).toBeHidden();
    await expect(matchingDialog(page)).toBeVisible();
    await escape(page); // and the next one closes the dialog: nothing is left holding it
    await expect(matchingDialog(page)).toBeHidden();
    await expect(drawerOf(page)).toBeVisible();
  });

  test("(4) the over-fill question in fill mode: Escape closes only the question", async ({ page, api }) => {
    await openPanel(page);
    await miniRow(page, "The Tower").click();
    await answerRow(page, "SPOKE").click();
    await expect(question(page)).toBeVisible();
    await escape(page);
    await expect(question(page)).toBeHidden();
    await expect(page.getByText(/^Filling The Tower — /)).toBeVisible(); // the fill is the next layer
    await expect(matchingDialog(page)).toBeVisible();
    await escape(page);
    await expect(page.getByText(/^Filling The Tower — /)).toBeHidden();
    await expect(matchingDialog(page)).toBeVisible();
    expect(api.mutations()).toEqual([]);
  });

  test("(5) the Edit dialog: Escape closes only it", async ({ page, api }) => {
    await openPanel(page);
    await menuButton(page, "SPOKE").click();
    await page.getByRole("menuitem", { name: "Edit" }).click();
    const edit = page.getByRole("dialog", { name: "Edit given answer" });
    await expect(edit).toBeVisible();
    await escape(page);
    await expect(edit).toBeHidden();
    await expect(matchingDialog(page)).toBeVisible();
    await escape(page);
    await expect(matchingDialog(page)).toBeHidden();
    await expect(drawerOf(page)).toBeVisible();
    expect(api.mutations()).toEqual([]);
  });

  test("(6) the Also on… list: Escape closes only it", async ({ page, api }) => {
    await openPanel(page);
    await setFilter(page, "All");
    await menuButton(page, "NORTH").click();
    await page.getByRole("menuitem", { name: "Also on…" }).click();
    const list = page.getByRole("dialog", { name: "Also put NORTH on" });
    await expect(list).toBeVisible();
    await escape(page);
    await expect(list).toBeHidden();
    await expect(matchingDialog(page)).toBeVisible();
    await expect(onCell(page, "NORTH")).toHaveText("The Star");
    expect(api.mutations()).toEqual([]);
  });

  test("(7) the Expect box: Escape cancels only the edit", async ({ page, api }) => {
    await openPanel(page);
    await miniCell(page, "The Wheel", "expect").getByRole("button").click();
    const box = page.getByRole("textbox", { name: "Expected given answers" });
    await expect(box).toBeFocused();
    await page.keyboard.type("7");
    await escape(page);
    await expect(box).toHaveCount(0);
    await expect(matchingDialog(page)).toBeVisible();
    await escape(page);
    await expect(matchingDialog(page)).toBeHidden();
    expect(api.mutations()).toEqual([]);
  });

  test("(8) a selected answer with its menu open: the menu first, the selection stays", async ({ page }) => {
    await openPanel(page);
    await answerRow(page, "SPOKE").click();
    await menuButton(page, "SPOKE").click();
    await expect(page.getByRole("menu")).toBeVisible();
    await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
    await escape(page);
    await expect(page.getByRole("menu")).toBeHidden();
    await expect(answerRow(page, "SPOKE")).toHaveAttribute("aria-pressed", "true");
    await expect(hint(page)).toHaveText("Now tap a mini for SPOKE.");
    await escape(page);
    await expect(pressed(page)).toHaveCount(0);
    await expect(matchingDialog(page)).toBeVisible();
    await escape(page);
    await expect(matchingDialog(page)).toBeHidden();
  });

  test("(10) a menu on a row that leaves the list never traps the dialog", async ({ page, api }) => {
    await openPanel(page);
    await menuButton(page, "SPOKE").click();
    await expect(page.getByRole("menu")).toBeVisible();
    await api.fromOutside((a) => a.placeGiven(ID.SPOKE, [WHEEL]));
    await expect(answerRow(page, "SPOKE")).toHaveCount(0); // placed: gone from Unplaced
    await expect(page.getByRole("menu")).toBeHidden();
    await escape(page);
    // OBSERVED: the first Escape already closes the dialog (the brief allowed up to two).
    await expect(matchingDialog(page)).toBeHidden();
    await expect(drawerOf(page)).toBeVisible();
    expect(api.mutations()).toEqual([]);
  });

  test("the X closes the dialog whatever it holds", async ({ page }) => {
    await openPanel(page);
    await answerRow(page, "SPOKE").click();
    await closeX(matchingDialog(page)).click();
    await expect(matchingDialog(page)).toBeHidden();
    await page.getByRole("button", { name: "Sort onto minis" }).click();
    await miniRow(page, "The Moon").click(); // fill mode
    await closeX(matchingDialog(page)).click();
    await expect(matchingDialog(page)).toBeHidden();
    await page.getByRole("button", { name: "Sort onto minis" }).click();
    await miniCell(page, "The Wheel", "expect").getByRole("button").click(); // the Expect box open
    await closeX(matchingDialog(page)).click();
    await expect(matchingDialog(page)).toBeHidden();
    await expect(drawerOf(page)).toBeVisible();
  });

  test("a click on the overlay closes the dialog whatever it holds", async ({ page }) => {
    await openPanel(page);
    await answerRow(page, "SPOKE").click();
    await page.mouse.click(8, 450);
    await expect(matchingDialog(page)).toBeHidden();
    await page.getByRole("button", { name: "Sort onto minis" }).click();
    await miniRow(page, "The Moon").click();
    await page.mouse.click(8, 450);
    await expect(matchingDialog(page)).toBeHidden();
    await expect(drawerOf(page)).toBeVisible();
  });
});
