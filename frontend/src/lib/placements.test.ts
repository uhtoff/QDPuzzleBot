import { describe, expect, it } from "vitest";
import { answerState, chipsFor, answerTargetCodes } from "./placements";

const ans = (id: number, placements: number[] = [], no_meta = false) => ({
  id,
  answer: `A${id}`,
  position: id,
  no_meta,
  placements,
});

describe("answerState", () => {
  it("is assigned when it has a placement", () => {
    expect(answerState(ans(1, [5]))).toBe("assigned");
  });
  it("assigned beats excluded", () => {
    expect(answerState(ans(1, [5], true))).toBe("assigned");
  });
  it("is excluded when no_meta and unplaced", () => {
    expect(answerState(ans(1, [], true))).toBe("excluded");
  });
  it("is unassigned when neither", () => {
    expect(answerState(ans(1))).toBe("unassigned");
  });
});

describe("chipsFor", () => {
  const two = { answers: [ans(1, [5]), ans(2)] };
  it("is empty for fewer than two answers", () => {
    expect(chipsFor({ answers: [] }, false)).toEqual([]);
    expect(chipsFor({ answers: [ans(1)] }, true)).toEqual([]);
  });
  it("returns every answer in a meta column", () => {
    expect(chipsFor(two, false).map((a) => a.id)).toEqual([1, 2]);
  });
  it("returns only unassigned answers in the Unassigned column", () => {
    expect(chipsFor(two, true).map((a) => a.id)).toEqual([2]);
  });
  it("never shows an excluded answer in Unassigned", () => {
    const p = { answers: [ans(1, [], true), ans(2), ans(3, [5])] };
    expect(chipsFor(p, true).map((a) => a.id)).toEqual([2]);
  });
});

describe("answerTargetCodes", () => {
  it("keeps only coded groups that have a target puzzle", () => {
    const board = [
      { group_code: "A", target_puzzle_id: 5 },
      { group_code: "B", target_puzzle_id: null },
      { group_code: "C", target_puzzle_id: 0 },
      { group_code: null, target_puzzle_id: 9 },
      { group_code: "D", target_puzzle_id: 7 },
    ];
    expect([...answerTargetCodes(board)]).toEqual(["A", "D"]);
  });
});
