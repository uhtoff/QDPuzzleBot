import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import { DEFAULT_CREATE_TYPE, metaTypeLabel } from "../components/CreateControls";
import {
  deleteGroupAllLabel, deleteGroupConsequence, deleteGroupHeading, deleteGroupKeepLabel,
} from "./deleteRound";

// Guard (user, 2026-11-30): the dashboard says "group" for the generic
// TagGroup concept, never "round" (the Discord commands went first, 92bf70ca).
// Internal names (deleteRound.ts, openRound, the "Round" create value) stay.

function puzzle(id: number, name: string, rounds: number[], is_meta = false): Puzzle {
  return {
    id, name, is_meta, meta_kind: is_meta ? "meta" : null,
    rounds: rounds.map((r) => ({ id: r, group_code: `G${r}`, is_target_of: false })),
  } as unknown as Puzzle;
}

function group(puzzles: Puzzle[], target: number | null, type: string): BoardGroup {
  return {
    tag_group_id: 1, name: "Alpha", group_code: "G1", puzzles, target_puzzle_id: target,
    group_type: type, has_category: true,
  } as unknown as BoardGroup;
}

const SHAPES: BoardGroup[] = [
  group([puzzle(3, "C", [1], true), puzzle(4, "A", [1]), puzzle(5, "B", [1, 2])], 3, "Metapuzzle"),
  group([puzzle(3, "C", [1], true), puzzle(9, "Sub", [1], true)], 3, "Metapuzzle"),
  group([puzzle(4, "A", [1]), puzzle(5, "B", [1, 2])], null, "Group"),
  group([puzzle(3, "C", [1], true)], 3, "Capstone"),
];

describe("dashboard group wording never says round", () => {
  it("the delete dialog's labels and warnings", () => {
    const texts = SHAPES.flatMap((g) => [
      deleteGroupHeading(g), deleteGroupKeepLabel(g), deleteGroupAllLabel(g) ?? "",
      deleteGroupConsequence(g, false), deleteGroupConsequence(g, true),
    ]);
    expect(texts.filter((t) => /\bround/i.test(t))).toEqual([]);
  });

  it("the New group type list (the value sent stays the server's)", () => {
    const types = ["Metapuzzle", "Group", "Capstone", "Runaround", "Round"];
    expect(types.map(metaTypeLabel)).toEqual(
      ["Metapuzzle", "Group", "Capstone", "Runaround", "Round (Metapuzzle, meta named \"X - meta\")"]);
  });

  // Guard (user, 2026-12-03): the dialog starts on a plain Group, the safe way
  // to file a round whose shape is not known yet (the user guide says so).
  it("the New group dialog starts on Group", () => {
    expect(DEFAULT_CREATE_TYPE).toBe("Group");
  });
});
