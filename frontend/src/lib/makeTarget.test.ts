import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import { canMakeTarget, makeTargetLabel, tagResetNote } from "./makeTarget";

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
  it("hides it on a minimeta", () => {
    expect(canMakeTarget(puzzle({ is_minimeta: true }), group(), true)).toBe(false);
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

describe("tagResetNote", () => {
  it("names each target type's default tag", () => {
    expect(tagResetNote("Bog", "Metapuzzle")).toBe(
      "Every puzzle in Bog will have its tag reset to feeds (the default for a meta).");
    expect(tagResetNote("Bog", "Capstone")).toBe(
      "Every puzzle in Bog will have its tag reset to informs (the default for a capstone).");
    expect(tagResetNote("Bog", "Runaround")).toBe(
      "Every puzzle in Bog will have its tag reset to feeds (the default for a runaround).");
  });
  it("has nothing to say for a bare Group", () => {
    expect(tagResetNote("Bog", "Group")).toBeNull();
    expect(tagResetNote("Bog", null)).toBeNull();
  });
});
