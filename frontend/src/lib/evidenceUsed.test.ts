import { describe, expect, it } from "vitest";
import type { EvidenceItem } from "../types";
import { isEvidenceUsed, solvedPuzzleIds, withEvidenceUsed } from "./evidenceUsed";

const item = (over: Partial<EvidenceItem>): EvidenceItem =>
  ({ id: 1, target_puzzle_id: null, used: null, ...over }) as EvidenceItem;

describe("isEvidenceUsed", () => {
  const solved = new Set([5]);
  it("an unmarked item follows its target's solved state", () => {
    expect(isEvidenceUsed(item({ target_puzzle_id: 5 }), solved)).toBe(true);
    expect(isEvidenceUsed(item({ target_puzzle_id: 6 }), solved)).toBe(false);
  });
  it("an explicit not-used beats a solved target", () => {
    expect(isEvidenceUsed(item({ target_puzzle_id: 5, used: false }), solved)).toBe(false);
  });
  it("an explicit used needs no target; unmarked without a target is not used", () => {
    expect(isEvidenceUsed(item({ used: true }), solved)).toBe(true);
    expect(isEvidenceUsed(item({ used: null }), solved)).toBe(false);
  });
});

describe("solvedPuzzleIds", () => {
  it("includes solved puzzles and solved minis nested under unsolved parents", () => {
    const board = [{ puzzles: [
      { id: 1, solved: true, mini_puzzles: [] },
      { id: 2, solved: false, mini_puzzles: [{ id: 3, solved: true }, { id: 4, solved: false }] },
    ] }] as never;
    expect([...solvedPuzzleIds(board)].sort()).toEqual([1, 3]);
  });
});

describe("withEvidenceUsed", () => {
  it("changes only the named item", () => {
    const out = withEvidenceUsed([item({ id: 1 }), item({ id: 2 }), item({ id: 3 })], 2, true);
    expect(out.map((i) => i.used)).toEqual([null, true, null]);
  });
});
