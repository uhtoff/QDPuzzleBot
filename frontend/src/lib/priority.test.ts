// Priority ordering is a RELATIONAL property, so every case is asserted from
// one sort of the whole vocabulary rather than value by value: a single puzzle
// cannot have a wrong order. The vocabulary is bot/core/constants.py's
// PRIORITIES (["low", "medium", "high", "very high"], constants.py:37), which
// the dashboard picker mirrors in PuzzleEditCells.PRIORITY_OPTIONS.
//
// The rank table used to list only {high, low} and send everything else through
// a `?? medium` default, so "very high" — the one value whose whole point is to
// outrank "high" — sorted below it, indistinguishable from "medium".
import { describe, expect, it } from "vitest";
import { isTooLow, priorityColor, priorityRank, withPriorityApplied } from "./priority";

// Deliberately scrambled: an input already in rank order would pass against an
// implementation that ranked nothing at all.
const SCRAMBLED: (string | null)[] = [
  "solved",
  "low",
  null,
  "very high",
  "medium",
  "aggressively urgent", // not in PRIORITIES — the explicit unknown fallback
  "high",
];

describe("priorityRank", () => {
  it("orders the whole vocabulary most urgent first, unset last", () => {
    const sorted = [...SCRAMBLED].sort((a, b) => priorityRank(a) - priorityRank(b));
    // "aggressively urgent" ties with "medium" (the documented fallback) and
    // Array.prototype.sort is stable, so it keeps its input position behind it.
    expect(sorted).toEqual([
      "very high",
      "high",
      "medium",
      "aggressively urgent",
      "low",
      "solved",
      null,
    ]);
  });

  it("ranks an unrecognised priority as medium, not as most or least urgent", () => {
    expect(priorityRank("aggressively urgent")).toBe(priorityRank("medium"));
    expect(priorityRank("aggressively urgent")).toBeGreaterThan(priorityRank("high"));
    expect(priorityRank("aggressively urgent")).toBeLessThan(priorityRank("low"));
  });

  it("ranks legacy Title Case rows the same as canonical lowercase", () => {
    // Rows written before migration 041 may still hold "Very High"/"High".
    expect(priorityRank("Very High")).toBe(priorityRank("very high"));
    expect(priorityRank("High")).toBe(priorityRank("high"));
  });

  it("sorts an unset priority behind every set one, including low", () => {
    expect(priorityRank(null)).toBeGreaterThan(priorityRank("low"));
    expect(priorityRank("")).toBe(priorityRank(null));
  });
});

describe("priorityColor", () => {
  it("gives each end of the vocabulary a distinct colour", () => {
    expect(priorityColor("low")).toBe("gray");
    expect(priorityColor("medium")).toBe("blue");
    expect(priorityColor("high")).toBe("red");
  });

  it("does not render 'very high' with the calm middle-of-the-road colour", () => {
    // The badge that shouted loudest used to be the one below it: "very high"
    // fell through to the default and came out the same blue as "medium".
    expect(priorityColor("very high")).not.toBe(priorityColor("medium"));
    expect(priorityColor("very high")).toBe("red");
    expect(priorityColor("Very High")).toBe(priorityColor("very high"));
  });

  it("colours an unrecognised or unset priority as medium", () => {
    expect(priorityColor("aggressively urgent")).toBe(priorityColor("medium"));
    expect(priorityColor(null)).toBe(priorityColor("medium"));
  });
});

const info = (over = {}) => ({ own: null, unset: "medium", floor: null, floor_from: [], ...over });

describe("isTooLow", () => {
  it("is what sits below the floor, not the floor itself", () => {
    const held = info({ floor: "high", floor_from: ["Plum Meta"] });
    expect(["low", "medium", "high", "very high"].filter((p) => isTooLow(p, held))).toEqual(["low", "medium"]);
  });
  it("is nothing without one", () => {
    expect(isTooLow("low", info())).toBe(false);
    expect(isTooLow("low", undefined)).toBe(false);
  });
});

describe("withPriorityApplied", () => {
  const seed = { id: 9, priority: "medium", priority_info: info() };
  const plum = { id: 5, priority: "low", priority_info: info({ own: "low", unset: "high" }), mini_puzzles: [] };
  const fig = { id: 6, priority: "medium", priority_info: info(), mini_puzzles: [seed] };
  const board = [
    { tag_group_id: 1, target_puzzle_id: 5, priority: "low", priority_info: plum.priority_info, puzzles: [plum, fig] },
    { tag_group_id: 2, target_puzzle_id: 0, priority: "medium", priority_info: info(), puzzles: [fig] },
    { tag_group_id: 0, target_puzzle_id: 0, priority: null, puzzles: [] },
  ];
  const groups = (b: typeof board) => b.map((g) => g.priority);
  const puzzles = (b: typeof board) => b.map((g) => g.puzzles.map((p) => p.priority));

  it("sets a target and its group together, whichever was picked on", () => {
    for (const on of [{ puzzleId: 5 }, { groupId: 1 }]) {
      const after = withPriorityApplied(board, on, "very high");
      expect(groups(after)).toEqual(["very high", "medium", null]);
      expect(puzzles(after)).toEqual([["very high", "medium"], ["medium"], []]);
      expect(after[0].priority_info?.own).toBe("very high");
    }
  });
  it("sets a puzzle everywhere it is listed, and no group it is only in", () => {
    const after = withPriorityApplied(board, { puzzleId: 6 }, "high");
    expect(groups(after)).toEqual(["low", "medium", null]);
    expect(puzzles(after)).toEqual([["low", "high"], ["high"], []]);
  });
  it("sets a plain group alone", () => {
    const after = withPriorityApplied(board, { groupId: 2 }, "high");
    expect(groups(after)).toEqual(["low", "high", null]);
    expect(puzzles(after)).toEqual(puzzles(board));
  });
  it("reaches a child", () => {
    const after = withPriorityApplied(board, { puzzleId: 9 }, "high");
    expect(after[1].puzzles[0].mini_puzzles?.[0].priority).toBe("high");
    expect(after[1].puzzles[0].priority).toBe("medium");
  });
  it("goes back to what it would show on follow", () => {
    const after = withPriorityApplied(board, { puzzleId: 5 }, "follow");
    expect(after[0].priority).toBe("high");
    expect(after[0].puzzles[0].priority_info?.own).toBeNull();
  });
});
