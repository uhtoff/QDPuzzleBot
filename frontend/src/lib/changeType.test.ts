import { describe, expect, it } from "vitest";
import {
  changeTypeToast, chosenOnTarget, chosenTarget, deleteTargetOption, deleteTargetWarning, keepOnlyNote,
  keepTargetOption, keptMessage, keptUnknownMessage, promoteMessage, toGroupMessage,
  type ChangeTypePreview,
} from "./changeType";

const PLUM: ChangeTypePreview = {
  target: { id: 9, name: "Plum" }, can_delete: true, target_chat_used: false, kept: null,
};

describe("chosenOnTarget", () => {
  it("keeps when nothing was picked", () => {
    expect(chosenOnTarget(null, PLUM)).toBe("keep");
  });
  it("deletes the puzzle Delete was picked for", () => {
    expect(chosenOnTarget(9, PLUM)).toBe("delete");
  });
  it("keeps when the target is a different puzzle by now", () => {
    expect(chosenOnTarget(8, PLUM)).toBe("keep");
  });
  it("keeps when the puzzle may not be deleted, or nothing is known about it", () => {
    expect(chosenOnTarget(9, { ...PLUM, can_delete: false })).toBe("keep");
    expect(chosenOnTarget(9, undefined)).toBe("keep");
    expect(chosenOnTarget(9, { ...PLUM, target: null })).toBe("keep");
  });
});

describe("the two options", () => {
  it("name the puzzle and what goes with it", () => {
    expect(keepTargetOption("Plum")).toBe("Keep Plum in the group");
    expect(deleteTargetOption("Plum")).toBe("Delete Plum: its chat, sheet and record");
  });
  it("the warning is stronger when people have posted", () => {
    const quiet = deleteTargetWarning("Plum", false);
    const used = deleteTargetWarning("Plum", true);
    expect(quiet).toContain("This can't be undone.");
    expect(quiet).not.toContain("People have posted");
    expect(used).toContain("People have posted in its chat");
    expect(used).toContain("This can't be undone.");
  });
});

describe("keepOnlyNote", () => {
  it("says nothing when Delete is offered", () => {
    expect(keepOnlyNote("Plum", { data: PLUM, failed: false })).toBeNull();
  });
  it("says why Delete is not offered", () => {
    expect(keepOnlyNote("Plum", { data: { ...PLUM, can_delete: false }, failed: false }))
      .toBe("Plum can only be kept: the group has no Discord category of its own.");
    expect(keepOnlyNote("Plum", { data: undefined, failed: false }))
      .toBe("Checking whether Plum can be deleted instead…");
    expect(keepOnlyNote("Plum", { data: undefined, failed: true }))
      .toBe("Couldn't check whether Plum can be deleted, so it can only be kept for now.");
  });
  it("does not blame the category when the puzzle has left the group", () => {
    expect(keepOnlyNote("Plum", { data: { ...PLUM, target: null, can_delete: false }, failed: false }))
      .toBe("Plum is no longer this group's target, so there is nothing to delete.");
  });
});

describe("messages", () => {
  it("to a plain group: the feeders stay and so does the chat, where there is one", () => {
    expect(toGroupMessage("Orchard", true)).toBe(
      "Make Orchard a plain group? Its puzzles stay in it, untagged, and its general chat stays as it is.");
    expect(toGroupMessage("Orchard", false)).toBe(
      "Make Orchard a plain group? Its puzzles stay in it, untagged.");
  });
  it("to a meta: it gets its own channel and the chat is not replaced", () => {
    expect(promoteMessage("Orchard", "Metapuzzle", true)).toBe(
      "Make Orchard a Metapuzzle? This creates its target puzzle, with a Google sheet and a channel of its own. Its general chat stays as it is.");
    expect(promoteMessage("Orchard", "Capstone", false)).not.toContain("chat");
  });
});

describe("changeTypeToast", () => {
  it("says the new type", () => {
    expect(changeTypeToast("Orchard", "Capstone", null, {})).toBe('"Orchard" is now a Capstone.');
    expect(changeTypeToast("Orchard", "Group", null, {})).toBe('"Orchard" is now a plain group.');
  });
  it("claims a deletion only when the server says so", () => {
    expect(changeTypeToast("Orchard", "Group", "Plum", { deleted: true }))
      .toBe('"Orchard" is now a plain group. Plum was deleted.');
    expect(changeTypeToast("Orchard", "Group", "Plum", { deleted: false }))
      .toBe('"Orchard" is now a plain group.');
    expect(changeTypeToast("Orchard", "Group", "Plum", {})).toBe('"Orchard" is now a plain group.');
  });
});

describe("going back to a type with a target", () => {
  const KEPT: ChangeTypePreview = {
    target: null, can_delete: false, target_chat_used: false, kept: { id: 9, name: "Plum" },
  };

  it("sends the kept puzzle unless a new one was picked", () => {
    expect(chosenTarget(false, KEPT)).toEqual({ kept: { id: 9, name: "Plum" } });
    expect(chosenTarget(true, KEPT)).toEqual({ newTarget: true });
  });
  it("sends no choice when there is nothing to choose, or nothing is known", () => {
    expect(chosenTarget(false, { ...KEPT, kept: null })).toEqual({});
    expect(chosenTarget(false, undefined)).toEqual({});
  });
  it("asks in the words Discord uses", () => {
    expect(keptMessage("Plum", "Capstone")).toBe("Plum is already in this group. Make it the capstone?");
  });
  it("explains the default when the group could not be checked", () => {
    expect(keptUnknownMessage("Plum", "Metapuzzle", false)).toBe(
      "Make Plum a Metapuzzle? If a puzzle named after the group is already in it and can be the meta, it is used. Otherwise a new one is made, with a Google sheet and a channel of its own.");
  });
  it("names in the toast the puzzle the server used, and says when it is new", () => {
    const used = (fresh: boolean) => ({ target: { id: 9, name: "Plum - meta", new: fresh } });
    expect(changeTypeToast("Plum", "Metapuzzle", null, used(false))).toBe(
      '"Plum" is now a Metapuzzle. Plum - meta is its meta.');
    expect(changeTypeToast("Plum", "Capstone", null, used(true))).toBe(
      '"Plum" is now a Capstone. Its capstone is a new puzzle, Plum - meta.');
  });
});
