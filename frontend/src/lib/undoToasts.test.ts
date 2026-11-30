import { describe, expect, it, vi } from "vitest";
import { UndoToasts } from "./undoToasts";

describe("UndoToasts", () => {
  it("a newer move of the same answer retires the older toast", () => {
    const t = new UndoToasts();
    const old = vi.fn();
    t.add("t1", { puzzleId: 1, answerId: 10 }, old);
    expect(t.supersede({ puzzleId: 1, answerId: 10 })).toEqual(["t1"]);
    expect(old).toHaveBeenCalledTimes(1);
    // Retired once only.
    expect(t.supersede({ puzzleId: 1, answerId: 10 })).toEqual([]);
    expect(old).toHaveBeenCalledTimes(1);
  });

  it("leaves toasts for other answers and other puzzles alone", () => {
    const t = new UndoToasts();
    const sameP = vi.fn();
    const otherP = vi.fn();
    t.add("a", { puzzleId: 1, answerId: 11 }, sameP);
    t.add("b", { puzzleId: 2, answerId: 10 }, otherP);
    expect(t.supersede({ puzzleId: 1, answerId: 10 })).toEqual([]);
    expect(sameP).not.toHaveBeenCalled();
    expect(otherP).not.toHaveBeenCalled();
  });

  it("a whole-puzzle move retires every toast for that puzzle, and vice versa", () => {
    const t = new UndoToasts();
    const a = vi.fn();
    const b = vi.fn();
    t.add("a", { puzzleId: 1, answerId: 10 }, a);
    t.add("b", { puzzleId: 1, answerId: 11 }, b);
    expect(t.supersede({ puzzleId: 1, answerId: null }).sort()).toEqual(["a", "b"]);
    const c = vi.fn();
    t.add("c", { puzzleId: 1, answerId: null }, c);
    expect(t.supersede({ puzzleId: 1, answerId: 12 })).toEqual(["c"]);
    expect(c).toHaveBeenCalled();
  });

  it("a toast that closed or was used is forgotten", () => {
    const t = new UndoToasts();
    const a = vi.fn();
    t.add("a", { puzzleId: 1, answerId: 10 }, a);
    t.remove("a");
    expect(t.supersede({ puzzleId: 1, answerId: 10 })).toEqual([]);
    expect(a).not.toHaveBeenCalled();
  });
});
