import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import { KINDS, groupKind, kindAccentVar, kindColorVar } from "./MetaBadge";

describe("kind accent colours", () => {
  it("keeps a meta's accent unchanged", () => {
    expect(kindAccentVar(KINDS.meta)).toBe("var(--mantine-color-grape-6)");
  });

  it("gives a minimeta a clearly lighter accent than a meta's", () => {
    const accent = kindAccentVar(KINDS.minimeta);
    expect(accent).toBe("var(--mantine-color-grape-2)");
    expect(accent).not.toBe(kindAccentVar(KINDS.meta));
    // The badge keeps its own (readable) shade.
    expect(kindColorVar(KINDS.minimeta.color)).toBe("var(--mantine-color-grape-4)");
  });

  it("falls back to the badge colour without an accent", () => {
    expect(kindAccentVar(KINDS.capstone)).toBe("var(--mantine-color-orange-6)");
  });
});

describe("groupKind", () => {
  const cedar = { id: 7, is_meta: true, meta_kind: "capstone" } as Puzzle;
  const group = (over: Partial<BoardGroup>) => ({ bucket: null, target_puzzle_id: null, puzzles: [cedar], ...over }) as BoardGroup;

  it("is the target puzzle's kind", () => {
    expect(groupKind(group({ target_puzzle_id: 7 }))).toBe(KINDS.capstone);
  });

  it("is green for a plain group (user, 2027-01-01)", () => {
    const kind = groupKind(group({}));
    expect(kind && kindAccentVar(kind)).toBe("var(--mantine-color-green-6)");
    expect(groupKind(group({ target_puzzle_id: 0 }))).toBe(kind);
  });

  it("is none for Unassigned and Feeds Nothing, which are not groups", () => {
    expect(groupKind(group({ bucket: "unassigned" }))).toBeNull();
    expect(groupKind(group({ bucket: "feeds_nothing" }))).toBeNull();
  });

  it("is none, not a plain group's, when a filter hides the target", () => {
    expect(groupKind(group({ target_puzzle_id: 8 }))).toBeNull();
  });
});
