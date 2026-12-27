// One board→puzzles flatten. Five components each hand-rolled the
// "walk every group, dedupe puzzles by id" loop (one via an O(n²)
// findIndex); these pin the shared helper's dedupe and ordering.
import { describe, expect, it } from "vitest";
import { evidenceTargetOptions, puzzleOptions, puzzlesById } from "./boardPuzzles";
import type { BoardGroup, Puzzle } from "../types";

const puzzle = (id: number, name: string) => ({ id, name }) as Puzzle;
const group = (id: number, puzzles: Puzzle[]) =>
  ({ tag_group_id: id, puzzles }) as BoardGroup;

const BOARD = [
  group(1, [puzzle(10, "Alpha"), puzzle(11, "Bravo")]),
  // 11 is tagged into both groups; it must appear once.
  group(2, [puzzle(11, "Bravo"), puzzle(12, "Charlie")]),
];

describe("puzzlesById", () => {
  it("dedupes a puzzle tagged into several groups", () => {
    const byId = puzzlesById(BOARD);
    expect(Array.from(byId.keys())).toEqual([10, 11, 12]);
    expect(byId.get(11)?.name).toBe("Bravo");
  });
});

describe("puzzleOptions", () => {
  it("keeps board order and string values", () => {
    expect(puzzleOptions(BOARD)).toEqual([
      { value: "10", label: "Alpha" },
      { value: "11", label: "Bravo" },
      { value: "12", label: "Charlie" },
    ]);
  });
});

describe("evidenceTargetOptions", () => {
  const withMinis = (id: number, name: string, minis: number[]) =>
    ({ id, name, mini_puzzles: minis.map((m) => ({ id: m })) }) as unknown as Puzzle;
  const board = [
    group(1, [withMinis(10, "Parent", [20, 21]), withMinis(11, "Other", [])]),
  ];

  it("leaves out the parent of a mini source", () => {
    expect(evidenceTargetOptions(board, 21)).toEqual([{ value: "11", label: "Other" }]);
  });

  it("still lists the parent for a clue from a sibling puzzle", () => {
    expect(evidenceTargetOptions(board, 11).map((o) => o.value)).toEqual(["10", "11"]);
  });

  it("lists everything for a sourceless clue", () => {
    expect(evidenceTargetOptions(board, null).map((o) => o.value)).toEqual(["10", "11"]);
  });

  it("puts capstones first, then other targets, then feeders, each in the usual order", () => {
    const p = (id: number, name: string, over: Partial<Puzzle> = {}) =>
      ({ id, name, is_meta: false, meta_kind: null, solved: false, priority: "Medium", ...over }) as Puzzle;
    const mixed = [
      group(1, [
        p(1, "Feeder"),
        p(2, "Urgent feeder", { priority: "Very High" }),
        p(3, "Meta", { is_meta: true, meta_kind: "meta" }),
        p(4, "Solved capstone", { is_meta: true, meta_kind: "capstone", solved: true }),
        p(5, "Solved meta", { is_meta: true, meta_kind: "meta", solved: true }),
        p(6, "Metameta", { is_meta: true, meta_kind: "metameta" }),
        p(7, "Capstone", { is_meta: true, meta_kind: "capstone" }),
        p(8, "Urgent meta", { is_meta: true, meta_kind: "meta", priority: "Very High" }),
      ]),
    ];
    expect(evidenceTargetOptions(mixed, null).map((o) => o.label)).toEqual([
      "Capstone", "Solved capstone",
      "Urgent meta", "Metameta", "Meta", "Solved meta",
      "Urgent feeder", "Feeder",
    ]);
  });
});
