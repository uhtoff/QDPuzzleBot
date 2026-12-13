import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import {
  makeTargetErrorOutcome,
  canMakeTarget, makeTargetConfirmLabel, makeTargetLabel, makeTargetToast, swapTagNote,
  promoteDefaultType,
} from "./makeTarget";

function group(over: Partial<BoardGroup> = {}): BoardGroup {
  return { tag_group_id: 1, name: "G", group_code: "g", puzzles: [], group_type: "Group",
    target_puzzle_id: null, ...over } as unknown as BoardGroup;
}
function puzzle(over: Partial<Puzzle> = {}, isTargetOf = false): Puzzle {
  return { id: 1, is_minimeta: false,
    rounds: [{ id: 1, name: "G", group_code: "g", is_target_of: isTargetOf, edges: [], group_type: "Group" }],
    ...over } as unknown as Puzzle;
}

describe("canMakeTarget", () => {
  it("offers it to an organiser on an ordinary member", () => {
    expect(canMakeTarget(puzzle(), group(), true)).toBe(true);
  });
  it("hides it from non-organisers", () => {
    expect(canMakeTarget(puzzle(), group(), false)).toBe(false);
  });
  it("hides it on the group's own target", () => {
    expect(canMakeTarget(puzzle({}, true), group(), true)).toBe(false);
  });
  it("offers it on a puzzle with minis", () => {
    expect(canMakeTarget(puzzle({ is_minimeta: true }), group(), true)).toBe(true);
  });
  it("hides it in the Unassigned column (no group code)", () => {
    expect(canMakeTarget(puzzle(), group({ group_code: null }), true)).toBe(false);
  });
  it("hides it when the puzzle is not in this column's group", () => {
    expect(canMakeTarget(puzzle(), group({ group_code: "other" }), true)).toBe(false);
  });
});

describe("makeTargetLabel", () => {
  it("names the kind of a group that has a target", () => {
    expect(makeTargetLabel(group({ group_type: "Capstone", target_puzzle_id: 9 }))).toBe("Make this the capstone");
    expect(makeTargetLabel(group({ group_type: "Runaround", target_puzzle_id: 9 }))).toBe("Make this the runaround");
    expect(makeTargetLabel(group({ group_type: "Metapuzzle", target_puzzle_id: 9 }))).toBe("Make this the meta");
  });
  it("asks for a type on a bare Group", () => {
    expect(makeTargetLabel(group())).toBe("Make this the meta…");
  });
});

describe("swapTagNote", () => {
  it("says the other puzzles keep their tags, naming the kind that moves", () => {
    expect(swapTagNote("Bog", "Metapuzzle")).toBe(
      "The other puzzles in Bog keep their tags; only the meta moves.");
    expect(swapTagNote("Bog", "Capstone")).toBe(
      "The other puzzles in Bog keep their tags; only the capstone moves.");
    expect(swapTagNote("Bog", "Runaround")).toBe(
      "The other puzzles in Bog keep their tags; only the runaround moves.");
  });
  it("has nothing to say for a bare Group", () => {
    expect(swapTagNote("Bog", "Group")).toBeNull();
    expect(swapTagNote("Bog", null)).toBeNull();
  });
});

describe("makeTargetConfirmLabel", () => {
  it("names the old target when it is to be deleted", () => {
    expect(makeTargetConfirmLabel("delete", "Old Meta", "capstone")).toBe(
      "Delete Old Meta and make this the capstone");
  });
  it("is a plain Confirm for keep and remove", () => {
    expect(makeTargetConfirmLabel("keep", "Old Meta", "meta")).toBe("Confirm");
    expect(makeTargetConfirmLabel("remove", "Old Meta", "meta")).toBe("Confirm");
  });
});

describe("makeTargetToast", () => {
  it("claims a deletion only when the server says it happened", () => {
    expect(makeTargetToast("New", "Bog", "meta", { deleted: true, delete_note: "Old was deleted." }))
      .toEqual({ message: '"New" is now the meta of "Bog". Old was deleted.', deleteWarning: null });
  });
  it("turns a failed delete into a separate warning", () => {
    const note = "Old could not be deleted (its sheet delete failed); it is now a loose puzzle — run `!delete_puzzle` in its channel to retry.";
    expect(makeTargetToast("New", "Bog", "meta", { deleted: false, delete_note: note }))
      .toEqual({ message: '"New" is now the meta of "Bog".', deleteWarning: note });
  });
  it("says nothing about deletion when none ran", () => {
    expect(makeTargetToast("New", "Bog", "capstone", {}))
      .toEqual({ message: '"New" is now the capstone of "Bog".', deleteWarning: null });
  });
});

describe("makeTargetErrorOutcome", () => {
  it("closes the dialog on target_changed and invites a retry", () => {
    expect(makeTargetErrorOutcome("target_changed", "server text", "Beta")).toEqual({
      close: true,
      message: "Beta's target changed while this was open — reopen the menu to try again.",
    });
  });

  it("keeps the dialog open with the server's message otherwise", () => {
    for (const slug of ["is_mini", "not_member", undefined]) {
      expect(makeTargetErrorOutcome(slug, "server text", "Beta")).toEqual({
        close: false, message: "server text",
      });
    }
  });
});

describe("promoteDefaultType", () => {
  it("defaults a bare Group to Metapuzzle", () => {
    expect(promoteDefaultType(group({ group_type: "Group" }))).toBe("Metapuzzle");
  });
  it("keeps the stored type of a typed group left with no target", () => {
    // Review 2026-11-29 G2: a Capstone whose swap failed half-way must not
    // default to Metapuzzle, which would retype it and re-tag every member.
    expect(promoteDefaultType(group({ group_type: "Capstone" }))).toBe("Capstone");
    expect(promoteDefaultType(group({ group_type: "Runaround" }))).toBe("Runaround");
  });
});
