import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import {
  deleteGroupAllLabel, deleteGroupConsequence, deleteGroupHeading, deleteGroupKeepLabel,
} from "./deleteRound";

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

// Copy changed deliberately 2026-11-30 (Russ): the heading asks about the
// puzzles, the options answer it ("Keep all 4" / "Delete 3 of them"), the
// full-delete option names what it keeps anyway, and the red warning only
// says what is destroyed.

// Russ's example: Meta One, meta "Gamma", 4 other puzzles, "Shared" also in
// another group.
const META_ONE = {
  ...group([puzzle(3, "Gamma", [1], true, "meta"), puzzle(4, "A", [1]),
    puzzle(5, "Shared", [1, 2]), puzzle(6, "B", [1]), puzzle(7, "C", [1])], 3, "Metapuzzle"),
  name: "Meta One",
} as BoardGroup;

// Russ's example: a metameta whose other members are both sub-metas.
const META_META = {
  ...group([puzzle(3, "Meta Meta", [1], true, "metameta"),
    puzzle(8, "Meta Two", [1], true, "meta"), puzzle(9, "Gamma", [1], true, "meta")],
  3, "Metapuzzle"),
  name: "Meta Meta",
} as BoardGroup;

describe("group with a target, both options", () => {
  it("Meta One: heading asks about the others; options answer it", () => {
    expect(deleteGroupHeading(META_ONE)).toBe(
      "Deleting the group always deletes its meta \"Gamma\". What about its other 4 puzzles?");
    expect(deleteGroupKeepLabel(META_ONE)).toBe("Keep all 4");
    expect(deleteGroupAllLabel(META_ONE)).toBe(
      "Delete 3 of them (\"Shared\" is also in another group, so it's kept)");
  });

  it("every other puzzle deletable, two of them: Keep both / Delete both", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(4, "A", [1]), puzzle(6, "D", [1])],
      3, "Capstone");
    expect(deleteGroupHeading(g)).toBe(
      "Deleting the group always deletes its capstone \"C\". What about its other 2 puzzles?");
    expect(deleteGroupKeepLabel(g)).toBe("Keep both");
    expect(deleteGroupAllLabel(g)).toBe("Delete both");
  });

  it("three or more, all deletable: Keep all N / Delete all N", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(4, "A", [1]), puzzle(6, "D", [1]),
      puzzle(7, "E", [1])], 3, "Metapuzzle");
    expect(deleteGroupKeepLabel(g)).toBe("Keep all 3");
    expect(deleteGroupAllLabel(g)).toBe("Delete all 3");
  });

  it("one other puzzle: Keep it / Delete it", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(4, "A", [1])], 3, "Runaround");
    expect(deleteGroupHeading(g)).toBe(
      "Deleting the group always deletes its runaround \"C\". What about its other puzzle?");
    expect(deleteGroupKeepLabel(g)).toBe("Keep it");
    expect(deleteGroupAllLabel(g)).toBe("Delete it");
  });

  it("several kept, mixed kinds: one note, they're kept", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(4, "A", [1]), puzzle(5, "B", [1, 2]),
      puzzle(6, "E", [1, 3]), puzzle(9, "Sub", [1], true, "meta")], 3, "Metapuzzle");
    expect(deleteGroupAllLabel(g)).toBe(
      "Delete 1 of them (\"B\" and \"E\" are also in other groups; \"Sub\" is another " +
      "group's meta, so they're kept)");
  });
});

describe("only the keep option", () => {
  it("Meta Meta: no choice; the heading says the sub-metas are kept, and why", () => {
    expect(deleteGroupAllLabel(META_META)).toBeNull();
    expect(deleteGroupKeepLabel(META_META)).toBe("Keep both");
    expect(deleteGroupHeading(META_META)).toBe(
      "Deleting the group always deletes its meta \"Meta Meta\". Its other 2 puzzles are kept: " +
      "\"Meta Two\" and \"Gamma\" are other groups' metas.");
  });

  it("mixes a shared feeder with another group's meta", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(5, "B", [1, 2]),
      puzzle(9, "Sub", [1], true, "capstone")], 3, "Metapuzzle");
    expect(deleteGroupAllLabel(g)).toBeNull();
    expect(deleteGroupHeading(g)).toBe(
      "Deleting the group always deletes its meta \"C\". Its other 2 puzzles are kept: " +
      "\"B\" is also in another group; \"Sub\" is another group's capstone.");
  });

  it("one shared feeder: singular", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(5, "B", [1, 2])], 3, "Metapuzzle");
    expect(deleteGroupAllLabel(g)).toBeNull();
    expect(deleteGroupHeading(g)).toBe(
      "Deleting the group always deletes its meta \"C\". Its other puzzle is kept: " +
      "\"B\" is also in another group.");
  });

  it("only its target: just what always goes", () => {
    const g = group([puzzle(3, "C", [1], true)], 3, "Metapuzzle");
    expect(deleteGroupAllLabel(g)).toBeNull();
    expect(deleteGroupHeading(g)).toBe("Deleting the group always deletes its meta \"C\".");
  });
});

describe("group with no target", () => {
  it("asks about its puzzles; options answer it", () => {
    const bare = group([puzzle(4, "A", [1]), puzzle(5, "B", [1, 2]), puzzle(6, "D", [1])],
      null, "Group");
    expect(deleteGroupHeading(bare)).toBe(
      "Deleting the group always deletes its general chat channel. What about its 3 puzzles?");
    expect(deleteGroupKeepLabel(bare)).toBe("Keep all 3");
    expect(deleteGroupAllLabel(bare)).toBe(
      "Delete 2 of them (\"B\" is also in another group, so it's kept)");
  });

  it("nothing deletable: a single-line heading", () => {
    const bare = group([puzzle(4, "A", [1, 2]), puzzle(5, "B", [1, 3])], null, "Group");
    expect(deleteGroupAllLabel(bare)).toBeNull();
    expect(deleteGroupHeading(bare)).toBe(
      "Deleting the group always deletes its general chat channel. Its 2 puzzles are kept: " +
      "\"A\" and \"B\" are also in other groups.");
  });

  it("no category (a chatless group): says it has no channel of its own", () => {
    const bare = group([puzzle(4, "A", [1])], null, "Group", false);
    expect(deleteGroupHeading(bare)).toBe(
      "This group has no channel or category of its own. What about its only puzzle?");
  });
});

describe("deleteGroupConsequence", () => {
  it("keep: names the target that goes, no counts", () => {
    expect(deleteGroupConsequence(META_ONE, false)).toBe(
      "This permanently deletes \"Gamma\" (its channel, chat history and sheet tab), the " +
      "group's general chat channel if it has one, and its Discord category. Kept puzzles' " +
      "channels move to another group they're in, or else the hunt's general category. " +
      "This cannot be undone.");
  });

  it("full delete: names every deleted puzzle, target first; no kept note", () => {
    expect(deleteGroupConsequence(META_ONE, true)).toBe(
      "This permanently deletes \"Gamma\", \"A\", \"B\" and \"C\" (their channels, chat " +
      "history and sheet tabs), the group's general chat channel if it has one, and its " +
      "Discord category. Kept puzzles' channels move to another group they're in, or else " +
      "the hunt's general category. This cannot be undone.");
  });

  it("full delete keeping nothing: no move sentence", () => {
    const g = group([puzzle(3, "C", [1], true), puzzle(4, "A", [1])], 3, "Metapuzzle");
    expect(deleteGroupConsequence(g, true)).toBe(
      "This permanently deletes \"C\" and \"A\" (their channels, chat history and sheet tabs), " +
      "the group's general chat channel if it has one, and its Discord category. " +
      "This cannot be undone.");
  });

  it("keep on a bare group: only its chat goes", () => {
    const bare = group([puzzle(4, "A", [1]), puzzle(5, "B", [1])], null, "Group");
    expect(deleteGroupConsequence(bare, false)).toBe(
      "This permanently deletes the group's general chat channel if it has one, and its " +
      "Discord category. Kept puzzles' channels move to another group they're in, or else " +
      "the hunt's general category. This cannot be undone.");
  });

  it("Meta Meta keep", () => {
    expect(deleteGroupConsequence(META_META, false)).toBe(
      "This permanently deletes \"Meta Meta\" (its channel, chat history and sheet tab), the " +
      "group's general chat channel if it has one, and its Discord category. Kept puzzles' " +
      "channels move to another group they're in, or else the hunt's general category. " +
      "This cannot be undone.");
  });
});

describe("deleteGroupConsequence: category and minis", () => {
  it("names the Discord category only when the group has one", () => {
    const inPlace = group(ROUND.puzzles, 3, "Metapuzzle", false);
    expect(deleteGroupConsequence(inPlace, false)).not.toContain("Discord category");
    expect(deleteGroupConsequence(inPlace, true)).not.toContain("Discord category");
    expect(deleteGroupConsequence(inPlace, false)).toContain(
      "general chat channel if it has one. Kept puzzles'");
    const bare = group([puzzle(4, "A", [1])], null, "Group", false);
    expect(deleteGroupConsequence(bare, false)).toBe(
      "This permanently deletes the group's general chat channel if it has one. Kept puzzles' " +
      "channels move to another group they're in, or else the hunt's general category. " +
      "This cannot be undone.");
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
