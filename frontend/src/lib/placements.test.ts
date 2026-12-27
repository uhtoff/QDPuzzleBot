import { describe, expect, it } from "vitest";
import { answerState, chipsFor, chipDropAction, answerTargetCodes, answerIsHome, greyedAnswerIds, isRealGroup } from "./placements";

const ans = (id: number, placements: number[] = [], feeds_nothing = false) => ({
  id,
  answer: `A${id}`,
  position: id,
  feeds_nothing,
  placements,
});

describe("a plain group (no target) is home to what is placed nowhere", () => {
  const two = { answers: [ans(1, [5]), ans(2), ans(3, [], true)], expected_answers: 3 };
  it("shows and un-greys only the unplaced answer", () => {
    const plain = { tag_group_id: 9, bucket: null, target_puzzle_id: 0 };
    expect(chipsFor(two, plain).map((a) => a.id)).toEqual([2]);
    expect([...greyedAnswerIds(two.answers, plain)]).toEqual([1, 3]);
  });
  it("a group with a target shows only what is placed on it", () => {
    expect(chipsFor(two, { tag_group_id: 5, bucket: null, target_puzzle_id: 90 }).map((a) => a.id)).toEqual([1]);
  });
});

describe("answerState", () => {
  it("is assigned when it has a placement", () => {
    expect(answerState(ans(1, [5]))).toBe("assigned");
  });
  it("assigned beats excluded", () => {
    expect(answerState(ans(1, [5], true))).toBe("assigned");
  });
  it("is excluded when feeds_nothing and unplaced", () => {
    expect(answerState(ans(1, [], true))).toBe("excluded");
  });
  it("is unassigned when neither", () => {
    expect(answerState(ans(1))).toBe("unassigned");
  });
});

describe("chipsFor", () => {
  const grp = (id: number, bucket: "unassigned" | "feeds_nothing" | null = null) => ({ tag_group_id: id, bucket });
  const two = { answers: [ans(1, [5]), ans(2)] };
  it("is empty for fewer than two answers", () => {
    expect(chipsFor({ answers: [] }, grp(5))).toEqual([]);
    expect(chipsFor({ answers: [ans(1)] }, grp(0, "unassigned"))).toEqual([]);
    expect(chipsFor({ answers: [ans(1)], expected_answers: 1 }, grp(0, "unassigned"))).toEqual([]);
  });
  it("shows a partial's answers: one answer in of two expected", () => {
    const partial = { answers: [ans(1, [5])], expected_answers: 2 };
    expect(chipsFor(partial, grp(5)).map((a) => a.id)).toEqual([1]);
    expect(chipsFor(partial, grp(6))).toEqual([]);
    const unplaced = { answers: [ans(1)], expected_answers: 2 };
    expect(chipsFor(unplaced, grp(0, "unassigned")).map((a) => a.id)).toEqual([1]);
  });
  it("real group column: only answers placed on that group", () => {
    const p = { answers: [ans(1, [5]), ans(2, [6]), ans(3, [5, 6]), ans(4)] };
    expect(chipsFor(p, grp(5)).map((a) => a.id)).toEqual([1, 3]);
    expect(chipsFor(p, grp(6)).map((a) => a.id)).toEqual([2, 3]);
  });
  it("a meta's card in its own group shows every answer, placed or not (user, 2026-12-09)", () => {
    // Tests, the meta of group 5: answer 1 unplaced, 2 on group 6, 3 feeds nothing.
    const meta = { answers: [ans(1), ans(2, [6]), ans(3, [], true)], expected_answers: 3,
                   rounds: [{ id: 5, is_target_of: true }, { id: 6, is_target_of: false }] };
    expect(chipsFor(meta, grp(5)).map((a) => a.id)).toEqual([1, 2, 3]);
    // Elsewhere it follows the feeder rule: only what is placed there.
    expect(chipsFor(meta, grp(6)).map((a) => a.id)).toEqual([2]);
    // A partial meta with one answer in, nowhere yet.
    const partial = { answers: [ans(1)], expected_answers: 2, rounds: [{ id: 5, is_target_of: true }] };
    expect(chipsFor(partial, grp(5)).map((a) => a.id)).toEqual([1]);
  });
  it("real group column: zero chips when the answers are placed elsewhere", () => {
    expect(chipsFor({ answers: [ans(1, [6]), ans(2)] }, grp(5))).toEqual([]);
  });
  it("Unassigned column: only unassigned answers, never excluded or placed", () => {
    const p = { answers: [ans(1, [], true), ans(2), ans(3, [5])] };
    expect(chipsFor(p, grp(0, "unassigned")).map((a) => a.id)).toEqual([2]);
    expect(chipsFor(two, grp(0, "unassigned")).map((a) => a.id)).toEqual([2]);
  });
  it("Feeds Nothing column: only excluded answers", () => {
    const p = { answers: [ans(1, [], true), ans(2), ans(3, [5]), ans(4, [], true)] };
    expect(chipsFor(p, grp(-1, "feeds_nothing")).map((a) => a.id)).toEqual([1, 4]);
  });
});

describe("chipDropAction", () => {
  const target = (tagGroupId: number, groupCode: string | null, hasTarget = true, bucket: "unassigned" | "feeds_nothing" | null = null) => ({
    tagGroupId,
    groupCode,
    hasTarget,
    bucket,
  });
  it("same column is a no-op, whatever the placements", () => {
    expect(chipDropAction({ placements: [] }, 5, target(5, "M"))).toEqual({ kind: "none" });
    expect(chipDropAction({ placements: [6] }, 5, target(5, "M"))).toEqual({ kind: "none" });
    expect(chipDropAction({ placements: [5, 6] }, 5, target(5, "M"))).toEqual({ kind: "none" });
    expect(chipDropAction({ placements: [5] }, 0, target(0, null, false, "unassigned"))).toEqual({ kind: "none" });
  });
  it("places only on another group with a target", () => {
    expect(chipDropAction({ placements: [6] }, 6, target(5, "M"))).toEqual({ kind: "place", groupCode: "M" });
    expect(chipDropAction({ placements: [] }, 0, target(5, "M"))).toEqual({ kind: "place", groupCode: "M" });
  });
  it("drop on Unassigned clears only if it has placements", () => {
    const u = target(0, null, false, "unassigned");
    expect(chipDropAction({ placements: [5] }, 5, u)).toEqual({ kind: "clear" });
    expect(chipDropAction({ placements: [] }, 5, u)).toEqual({ kind: "none" });
  });
  it("targetless group and Feeds Nothing are no-ops", () => {
    expect(chipDropAction({ placements: [] }, 6, target(5, "G", false))).toEqual({ kind: "none" });
    expect(chipDropAction({ placements: [] }, 6, target(-1, null, false, "feeds_nothing"))).toEqual({ kind: "none" });
  });
  it("already solely placed on the target is a no-op, but multi-placed is not", () => {
    expect(chipDropAction({ placements: [5] }, 6, target(5, "M"))).toEqual({ kind: "none" });
    expect(chipDropAction({ placements: [5, 7] }, 6, target(5, "M"))).toEqual({ kind: "place", groupCode: "M" });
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
  it("feeds-nothing column: home only when excluded", () => {
    expect(answerIsHome(ans(1, [], true), grp(-1, "feeds_nothing"))).toBe(true);
    expect(answerIsHome(ans(1), grp(-1, "feeds_nothing"))).toBe(false);
    expect(answerIsHome(ans(1, [7]), grp(-1, "feeds_nothing"))).toBe(false);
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
  it("in Feeds Nothing greys all but the excluded answers", () => {
    expect(greyedAnswerIds(answers, grp(-1, "feeds_nothing"))).toEqual(new Set([1, 2, 3]));
  });
});
