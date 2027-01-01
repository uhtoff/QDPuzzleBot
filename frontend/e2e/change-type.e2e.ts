// A group's Change type, to a plain Group: what happens to its target puzzle is the person's
// choice, kept unless they pick Delete. The Midway (group 11) has the target of the same name.
import type { Page } from "@playwright/test";
import type { FakeApi } from "./fakeApi";
import { expect, openBoard, still, test, toasts } from "./helpers";

const MIDWAY_GROUP = 11;
const TARGET = 101;
const PATH = `/api/tag_groups/${MIDWAY_GROUP}/change-type`;

const KEEP = "Keep The Midway in the group";
const DELETE = "Delete The Midway: its chat, sheet and record";

async function chooseType(page: Page, type: string) {
  await openBoard(page);
  await page.getByText("Arrange", { exact: true }).first().click();
  await page.getByLabel("Group actions").first().click();
  await page.getByRole("menuitem", { name: type, exact: true }).click();
  const dialog = page.getByRole("dialog", { name: `Change type to ${type}` });
  await still(dialog);
  return dialog;
}
const sent = (api: FakeApi) => api.mutations();

test.describe("change a group's type", () => {
  test("confirming untouched keeps the target", async ({ page, api }) => {
    const dialog = await chooseType(page, "Group");
    await expect(dialog.getByRole("radio", { name: KEEP })).toBeChecked();
    await expect(dialog.getByRole("radio", { name: DELETE })).not.toBeChecked();
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();

    await expect(dialog).toHaveCount(0);
    await expect.poll(() => sent(api)).toEqual([
      { method: "POST", path: PATH, body: { type: "Group", on_target: "keep" } },
    ]);
    await expect(toasts(page).filter({ hasText: '"The Midway" is now a plain group.' })).toBeVisible();
    await expect(toasts(page).filter({ hasText: "was deleted" })).toHaveCount(0);
  });

  test("picking Delete says what goes, and sends it with the puzzle it was picked for", async ({ page, api }) => {
    api.changeType.target_chat_used = true;
    const dialog = await chooseType(page, "Group");
    await expect(dialog.getByText("People have posted in its chat.", { exact: true })).toBeVisible();
    await dialog.getByRole("radio", { name: DELETE }).check();
    await expect(dialog.getByText(/This can't be undone\./)).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Change type", exact: true })).toHaveCount(0);

    // The dialog closes at once and a toast follows the work.
    const held = api.hold("change_type");
    await dialog.getByRole("button", { name: "Delete The Midway and change type" }).click();
    await held.arrived;
    await expect(dialog).toHaveCount(0);
    await expect(toasts(page).filter({ hasText: 'Changing "The Midway" to a plain group…' })).toBeVisible();
    held.release();

    await expect.poll(() => sent(api)).toEqual([
      { method: "POST", path: PATH, body: { type: "Group", on_target: "delete", expected_target_id: TARGET } },
    ]);
    await expect(toasts(page).filter({ hasText: '"The Midway" is now a plain group. The Midway was deleted.' })).toBeVisible();
  });

  test("a chat nobody has posted in is not said to be used", async ({ page }) => {
    const dialog = await chooseType(page, "Group");
    await expect(dialog.getByRole("radio", { name: DELETE })).toBeVisible();
    await expect(dialog.getByText(/People have posted/)).toHaveCount(0);
  });

  test("a group with no category of its own offers no Delete, and says why", async ({ page, api }) => {
    api.changeType.can_delete = false;
    const dialog = await chooseType(page, "Group");
    await expect(dialog.getByText("The Midway can only be kept: the group has no Discord category of its own.")).toBeVisible();
    await expect(dialog.getByRole("radio", { name: KEEP })).toBeChecked();
    await expect(dialog.getByRole("radio", { name: DELETE })).toHaveCount(0);
  });

  test("when the check fails Delete is not offered, and keeping still works", async ({ page, api }) => {
    api.changeType.fails = true;
    const dialog = await chooseType(page, "Group");
    await expect(dialog.getByText(/^Couldn't check whether The Midway can be deleted/)).toBeVisible();
    await expect(dialog.getByRole("radio", { name: DELETE })).toHaveCount(0);
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await expect.poll(() => sent(api).map((r) => r.body)).toEqual([{ type: "Group", on_target: "keep" }]);
  });

  test("a target that changed meanwhile is refused, and nothing is claimed", async ({ page, api }) => {
    const dialog = await chooseType(page, "Group");
    await dialog.getByRole("radio", { name: DELETE }).check();
    api.failNext("change_type", 409, { error: "target_changed" });
    await dialog.getByRole("button", { name: "Delete The Midway and change type" }).click();
    await expect(toasts(page).filter({ hasText: "The Midway's target changed while this was open" })).toBeVisible();
    await expect(toasts(page).filter({ hasText: "is now a plain group" })).toHaveCount(0);
  });

  test("a long name is shown whole, in a narrow window too", async ({ page, api }) => {
    const long = "The Ringmaster's Unreasonably Long and Winding Secret Ledger of Vanished Acrobats";
    api.puzzle(TARGET).name = long;
    api.changeType.target_chat_used = true;
    const dialog = await chooseType(page, "Group");
    await page.setViewportSize({ width: 768, height: 1024 });
    await dialog.getByRole("radio", { name: `Delete ${long}: its chat, sheet and record` }).check();
    const button = dialog.getByRole("button", { name: `Delete ${long} and change type` });
    await expect(button).toBeVisible();
    const cut = await dialog.evaluate((n) => Array.from(n.querySelectorAll("*"))
      .filter((el) => el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX !== "visible")
      .map((el) => String(el.className)));
    expect(cut).toEqual([]);
  });
});

// Going back: The Midway was made a plain group and kept its puzzle of the same name.
test.describe("change a plain group back", () => {
  test.beforeEach(({ api }) => {
    const group = api.detail.board.find((g) => g.tag_group_id === MIDWAY_GROUP)!;
    group.group_type = "Group";
    group.target_puzzle_id = 0;
  });
  const KEPT = "Make The Midway the meta";
  const NEW = "Make a new meta";

  test("confirming untouched sends the kept puzzle", async ({ page, api }) => {
    const dialog = await chooseType(page, "Metapuzzle");
    await expect(dialog.getByText("The Midway is already in this group. Make it the meta?")).toBeVisible();
    await expect(dialog.getByRole("radio", { name: KEPT })).toBeChecked();
    await expect(dialog.getByRole("radio", { name: NEW })).not.toBeChecked();
    const held = api.hold("change_type");
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await held.arrived;
    await expect(dialog).toHaveCount(0);
    held.release();

    await expect.poll(() => sent(api)).toEqual([
      { method: "POST", path: PATH, body: { type: "Metapuzzle", kept_puzzle_id: TARGET } },
    ]);
    await expect(toasts(page).filter({ hasText: '"The Midway" is now a Metapuzzle. The Midway is its meta.' })).toBeVisible();
  });

  test("a new puzzle can be picked instead", async ({ page, api }) => {
    const dialog = await chooseType(page, "Capstone");
    await dialog.getByRole("radio", { name: "Make a new capstone" }).check();
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await expect.poll(() => sent(api).map((r) => r.body)).toEqual([{ type: "Capstone", new_target: true }]);
    await expect(toasts(page).filter({ hasText: '"The Midway" is now a Capstone. Its capstone is a new puzzle, The Midway.' })).toBeVisible();
  });

  test("with no puzzle of that name nothing is asked", async ({ page, api }) => {
    api.puzzle(TARGET).name = "Damson";
    const dialog = await chooseType(page, "Metapuzzle");
    await expect(dialog.getByText(/^Make The Midway a Metapuzzle\? This creates its target puzzle/)).toBeVisible();
    await expect(dialog.getByRole("radio")).toHaveCount(0);
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await expect.poll(() => sent(api).map((r) => r.body)).toEqual([{ type: "Metapuzzle" }]);
  });

  test("when the check fails the dialog explains the default and sends no choice", async ({ page, api }) => {
    api.changeType.fails = true;
    const dialog = await chooseType(page, "Metapuzzle");
    await expect(dialog.getByText(/If a puzzle named after the group is already in it and can be the meta, it is used/)).toBeVisible();
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await expect.poll(() => sent(api).map((r) => r.body)).toEqual([{ type: "Metapuzzle" }]);
    // No choice was sent, and the toast still names the puzzle the server used.
    await expect(toasts(page).filter({ hasText: '"The Midway" is now a Metapuzzle. The Midway is its meta.' })).toBeVisible();
  });

  test("confirmed before the check has answered, no choice is sent", async ({ page, api }) => {
    const preview = api.hold("change_preview");
    const dialog = await chooseType(page, "Metapuzzle");
    await preview.arrived;
    await expect(dialog.getByRole("radio")).toHaveCount(0);
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await expect.poll(() => sent(api).map((r) => r.body)).toEqual([{ type: "Metapuzzle" }]);
    preview.release();
    await expect(toasts(page).filter({ hasText: '"The Midway" is now a Metapuzzle. The Midway is its meta.' })).toBeVisible();
  });

  test("a puzzle that changed meanwhile is refused, and nothing is claimed", async ({ page, api }) => {
    const dialog = await chooseType(page, "Metapuzzle");
    await expect(dialog.getByRole("radio", { name: KEPT })).toBeChecked();
    api.failNext("change_type", 409, { error: "choice_changed" });
    await dialog.getByRole("button", { name: "Change type", exact: true }).click();
    await expect(toasts(page).filter({ hasText: "The group The Midway has changed since this was asked, so nothing was changed. Try again." })).toBeVisible();
    await expect(toasts(page).filter({ hasText: "is now a" })).toHaveCount(0);
  });
});
