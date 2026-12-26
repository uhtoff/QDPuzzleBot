import { describe, expect, it } from "vitest";
import type { SolvedNote } from "../types";
import { solveToast, solvedMessage } from "./solveToast";

const note: SolvedNote = {
  puzzle_id: 7, name: "Otter", line: "Top marks.", backsolved: false, by: "Ann", solver_id: 42,
};

describe("solveToast", () => {
  it("shows the server's line to everyone but the solver", () => {
    expect(solveToast(note, 43)).toEqual({ title: '"Otter" solved by Ann', message: "Top marks." });
    expect(solveToast(note, 42)).toBeNull();
  });

  it("words a backsolve as one", () => {
    expect(solveToast({ ...note, backsolved: true, line: "Right answer, questionable methods." }, 43)).toEqual({
      title: '"Otter" backsolved by Ann',
      message: "Right answer, questionable methods.",
    });
  });

  it("shows it when the solver is not known, or this tab's user is not", () => {
    expect(solveToast({ ...note, solver_id: null }, 42)?.message).toBe("Top marks.");
    expect(solveToast(note, undefined)?.message).toBe("Top marks.");
    expect(solveToast({ ...note, by: null }, 43)?.title).toBe('"Otter" solved');
  });

  it("is nothing for a board push that is not a solve", () => {
    expect(solveToast(undefined, 43)).toBeNull();
    expect(solveToast({ ...note, line: "" }, 43)).toBeNull();
  });
});

describe("solvedMessage", () => {
  it("ends with the line when there is one", () => {
    expect(solvedMessage("Otter", false, "Top marks.")).toBe('Marked "Otter" solved. Top marks.');
    expect(solvedMessage("Otter", true, "Bold.")).toBe('Marked "Otter" backsolved. Bold.');
    expect(solvedMessage("Otter", false)).toBe('Marked "Otter" solved');
    expect(solvedMessage("Otter", true, null)).toBe('Marked "Otter" backsolved');
  });
});
