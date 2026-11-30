import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import { deleteGroupAllLabel, deleteGroupConsequence, deleteGroupKeepLabel } from "./deleteRound";

function puzzle(id: number, name: string, rounds: number[], is_meta = false,
                meta_kind: string | null = null): Puzzle {
  return {
    id, name, is_meta, meta_kind,
    rounds: rounds.map((r) => ({ id: r, group_code: `G${r}`, is_target_of: false })),
  } as unknown as Puzzle;
}

function group(puzzles: Puzzle[], target: number | null, type: string | null,
               has_category = true): BoardGroup {
  return {
    tag_group_id: 1, name: "Alpha", group_code: "G1", puzzles, target_puzzle_id: target,
    group_type: type, has_category,
  } as unknown as BoardGroup;
}

function withMinis(p: Puzzle, n: number): Puzzle {
  return { ...p, mini_puzzles: Array.from({ length: n }, (_, i) => ({ id: 100 + i })) } as Puzzle;
}

const ROUND = group(
  [puzzle(3, "C", [1], true), puzzle(4, "A", [1]), puzzle(5, "B", [1, 2]), puzzle(6, "D", [1])],
  3, "Metapuzzle");

describe("deleteGroupConsequence", () => {
  it("keep: names the target that IS deleted and counts the others kept", () => {
    expect(deleteGroupConsequence(ROUND, false)).toBe(
      "This permanently deletes the group's meta \"C\" (its channel, chat history and sheet " +
      "tab), its general chat channel if it has one, and its Discord category. The other 3 " +
      "puzzles are kept with their sheets and channels; their channels move to another group " +
      "they're in, or else the hunt's general category. This cannot be undone.");
  });

  it("keep on a bare group: only its chat goes", () => {
    const bare = group([puzzle(4, "A", [1]), puzzle(5, "B", [1])], null, "Group");
    expect(deleteGroupConsequence(bare, false)).toBe(
      "This permanently deletes the group's general chat channel and its Discord category. " +
      "Its 2 puzzles are kept with their sheets and channels; their channels move to another " +
      "group they're in, or else the hunt's general category. This cannot be undone.");
  });

  it("full delete: counts deleted and kept (shared feeders survive)", () => {
    const text = deleteGroupConsequence(ROUND, true);
    expect(text.startsWith("This permanently deletes 3 puzzles (")).toBe(true);
    expect(text).toContain(" \"B\" is shared with another group, so it's kept. Kept puzzles' channels move");
  });
});

describe("deleteGroupConsequence: category and minis", () => {
  it("names the Discord category only when the group has one", () => {
    const inPlace = group(ROUND.puzzles, 3, "Metapuzzle", false);
    const keep = deleteGroupConsequence(inPlace, false);
    const all = deleteGroupConsequence(inPlace, true);
    expect(keep).not.toContain("Discord category");
    expect(all).not.toContain("Discord category");
    expect(keep).toContain("its general chat channel if it has one. The other 3");
    const bare = group([puzzle(4, "A", [1])], null, "Group", false);
    expect(deleteGroupConsequence(bare, false)).toBe(
      "This permanently deletes the group's general chat channel. " +
      "Its 1 puzzle is kept with their sheets and channels; their channels move to another " +
      "group they're in, or else the hunt's general category. This cannot be undone.");
    expect(deleteGroupConsequence(ROUND, true)).toContain("and its Discord category.");
  });

  it("says the minis of deleted puzzles go too", () => {
    const minimetaTarget = group(
      [withMinis(puzzle(3, "C", [1], true), 2), puzzle(4, "A", [1])], 3, "Metapuzzle");
    expect(deleteGroupConsequence(minimetaTarget, false)).toContain(
      "\"C\" (its channel, chat history and sheet tab, and its 2 mini-puzzles)");
    // A full delete counts the minis of every deleted puzzle, not of kept ones.
    const full = group(
      [puzzle(3, "C", [1], true), withMinis(puzzle(4, "A", [1]), 1),
       withMinis(puzzle(5, "B", [1, 2]), 3)], 3, "Metapuzzle");
    expect(deleteGroupConsequence(full, true)).toContain(
      "The 1 mini-puzzle of a deleted minimeta goes too.");
    expect(deleteGroupConsequence(ROUND, true)).not.toContain("mini");
    expect(deleteGroupConsequence(ROUND, false)).not.toContain("mini");
  });
});

describe("deleteGroupKeepLabel", () => {
  it("says the target goes and how many stay", () => {
    expect(deleteGroupKeepLabel(ROUND)).toBe("Group and its meta — keep the other 3 puzzles");
    const bare = group([puzzle(4, "A", [1])], null, "Group");
    expect(deleteGroupKeepLabel(bare)).toBe("Group only — keep its 1 puzzle");
  });
});

// Russ, 2026-11-30: deleting a metameta whose only other member is a sub-meta
// offered "Round + all 1 puzzle", which reads as "delete the sub-meta". A full
// delete keeps other groups' targets and shared members, so the choice must
// count only what it really deletes, and vanish when it deletes nothing more.
describe("delete options count only what a full delete removes", () => {
  const METAMETA = {
    ...group([puzzle(3, "Meta Meta", [1], true, "metameta"), puzzle(9, "Sub Meta", [1], true, "meta")],
      3, "Metapuzzle"),
    name: "Meta Meta",
  } as BoardGroup;

  it("metameta: one option, and the sub-meta is named as kept", () => {
    expect(deleteGroupAllLabel(METAMETA)).toBeNull();
    expect(deleteGroupKeepLabel(METAMETA)).toBe("Group and its meta — keep the other 1 puzzle");
    expect(deleteGroupConsequence(METAMETA, false)).toContain(
      " \"Sub Meta\" is another group's meta, so it's kept.");
  });

  it("a shared feeder alone: one option, and the feeder is named as kept", () => {
    const shared = group([puzzle(3, "C", [1], true, "meta"), puzzle(5, "B", [1, 2])], 3, "Metapuzzle");
    expect(deleteGroupAllLabel(shared)).toBeNull();
    expect(deleteGroupConsequence(shared, false)).toContain(
      " \"B\" is shared with another group, so it's kept.");
  });

  it("deletable members: two options, counting only the exclusive members", () => {
    // C is the target; A and D are exclusive (deleted); B is shared (kept).
    expect(deleteGroupKeepLabel(ROUND)).toBe("Group and its meta — keep the other 3 puzzles");
    expect(deleteGroupAllLabel(ROUND)).toBe("Group, its meta and 2 other puzzles");
    const bare = group([puzzle(4, "A", [1]), puzzle(5, "B", [1, 2])], null, "Group");
    expect(deleteGroupAllLabel(bare)).toBe("Group and 1 puzzle");
  });
});
