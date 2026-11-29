import { describe, expect, it } from "vitest";
import { answerState, chipsFor, answerTargetCodes, answerIsHome, greyedAnswerIds, isRealGroup } from "./placements";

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

const grp = (tag_group_id: number, bucket: "unassigned" | "feeds_nothing" | null = null) => ({ tag_group_id, bucket });

describe("isRealGroup", () => {
  it("is true for a bucket-less group", () => {
    expect(isRealGroup(grp(7))).toBe(true);
  });
  it("is false for the Unassigned and Feeds Nothing buckets", () => {
    expect(isRealGroup(grp(0, "unassigned"))).toBe(false);
    expect(isRealGroup(grp(-1, "feeds_nothing"))).toBe(false);
  });
  it("falls back to the id when bucket is absent", () => {
    expect(isRealGroup({ tag_group_id: 0 })).toBe(false);
    expect(isRealGroup({ tag_group_id: -1 })).toBe(false);
    expect(isRealGroup({ tag_group_id: 3 })).toBe(true);
  });
});

describe("answerIsHome", () => {
  it("real group: home only when placed on it", () => {
    expect(answerIsHome(ans(1, [7]), grp(7))).toBe(true);
    expect(answerIsHome(ans(1, [8]), grp(7))).toBe(false);
    expect(answerIsHome(ans(1), grp(7))).toBe(false);
  });
  it("unassigned column: home only when unassigned (not placed, not excluded)", () => {
    expect(answerIsHome(ans(1), grp(0, "unassigned"))).toBe(true);
    expect(answerIsHome(ans(1, [7]), grp(0, "unassigned"))).toBe(false);
    expect(answerIsHome(ans(1, [], true), grp(0, "unassigned"))).toBe(false);
  });
  it("feeds-nothing column: never home", () => {
    expect(answerIsHome(ans(1, [], true), grp(-1, "feeds_nothing"))).toBe(false);
    expect(answerIsHome(ans(1), grp(-1, "feeds_nothing"))).toBe(false);
  });
});

describe("greyedAnswerIds", () => {
  const answers = [ans(1, [7]), ans(2, [8]), ans(3), ans(4, [], true)];
  it("is empty for a one-answer puzzle", () => {
    expect(greyedAnswerIds([ans(1, [8])], grp(7))).toEqual(new Set());
  });
  it("greys answers not placed on a real group", () => {
    expect(greyedAnswerIds(answers, grp(7))).toEqual(new Set([2, 3, 4]));
  });
  it("in Unassigned greys placed and excluded answers", () => {
    expect(greyedAnswerIds(answers, grp(0, "unassigned"))).toEqual(new Set([1, 2, 4]));
  });
  it("in Feeds Nothing greys everything", () => {
    expect(greyedAnswerIds(answers, grp(-1, "feeds_nothing"))).toEqual(new Set([1, 2, 3, 4]));
  });
});
