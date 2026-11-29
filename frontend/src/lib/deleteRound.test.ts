import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import { deleteGroupConsequence, deleteGroupKeepLabel } from "./deleteRound";

function puzzle(id: number, name: string, rounds: number[], is_meta = false): Puzzle {
  return {
    id, name, is_meta,
    rounds: rounds.map((r) => ({ id: r, group_code: `G${r}`, is_target_of: false })),
  } as unknown as Puzzle;
}

function group(puzzles: Puzzle[], target: number | null, type: string | null): BoardGroup {
  return {
    tag_group_id: 1, name: "Alpha", group_code: "G1", puzzles, target_puzzle_id: target,
    group_type: type,
  } as unknown as BoardGroup;
}

const ROUND = group(
  [puzzle(3, "C", [1], true), puzzle(4, "A", [1]), puzzle(5, "B", [1, 2]), puzzle(6, "D", [1])],
  3, "Metapuzzle");

describe("deleteGroupConsequence", () => {
  it("keep: names the target that IS deleted and counts the others kept", () => {
    expect(deleteGroupConsequence(ROUND, "round", false)).toBe(
      "This permanently deletes the round's meta \"C\" (its channel, chat history and sheet " +
      "tab), its general chat channel if it has one, and its Discord category. The other 3 " +
      "puzzles are kept with their sheets and channels; their channels move to another round " +
      "they're in, or else the hunt's general category. This cannot be undone.");
  });

  it("keep on a bare group: only its chat goes", () => {
    const bare = group([puzzle(4, "A", [1]), puzzle(5, "B", [1])], null, "Group");
    expect(deleteGroupConsequence(bare, "group", false)).toBe(
      "This permanently deletes the group's general chat channel and its Discord category. " +
      "Its 2 puzzles are kept with their sheets and channels; their channels move to another " +
      "group they're in, or else the hunt's general category. This cannot be undone.");
  });

  it("full delete: counts deleted and kept (shared feeders survive)", () => {
    const text = deleteGroupConsequence(ROUND, "round", true);
    expect(text.startsWith("This permanently deletes 3 puzzles (")).toBe(true);
    expect(text).toContain(" 1 puzzle shared with another round, or another round's target, is kept;");
  });
});

describe("deleteGroupKeepLabel", () => {
  it("says the target goes and how many stay", () => {
    expect(deleteGroupKeepLabel(ROUND, "round")).toBe("Round and its meta — keep the other 3 puzzles");
    const bare = group([puzzle(4, "A", [1])], null, "Group");
    expect(deleteGroupKeepLabel(bare, "group")).toBe("Group only — keep its 1 puzzle");
  });
});
