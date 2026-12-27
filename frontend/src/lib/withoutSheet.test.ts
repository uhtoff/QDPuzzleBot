import { describe, expect, it } from "vitest";
import { withoutSheet } from "../api";

const s = (...ids: number[]) => ids.map((id) => ({ id }));

describe("withoutSheet", () => {
  const detail = {
    board: [
      { puzzles: [{ id: 1, sheets: s(10, 11), mini_puzzles: [{ id: 2, sheets: s(20, 21) }] }, { id: 3 }] },
      { puzzles: [{ id: 1, sheets: s(10, 11), mini_puzzles: [{ id: 2, sheets: s(20, 21) }] }] },
    ],
    hunt_sheets: s(30, 31),
  };
  const ids = (d: typeof detail) => [
    ...d.board.map((g) => [g.puzzles[0].sheets, g.puzzles[0].mini_puzzles![0].sheets].map((l) => l!.map((x) => x.id))),
    d.hunt_sheets.map((x) => x.id),
  ];
  it("drops one sheet from every copy of its puzzle, and nothing else", () => {
    expect(ids(withoutSheet(detail, 10))).toEqual([[[11], [20, 21]], [[11], [20, 21]], [30, 31]]);
    expect(ids(withoutSheet(detail, 21))).toEqual([[[10, 11], [20]], [[10, 11], [20]], [30, 31]]);
    expect(ids(withoutSheet(detail, 30))).toEqual([[[10, 11], [20, 21]], [[10, 11], [20, 21]], [31]]);
    expect(ids(detail)).toEqual([[[10, 11], [20, 21]], [[10, 11], [20, 21]], [30, 31]]);   // untouched
  });
});
