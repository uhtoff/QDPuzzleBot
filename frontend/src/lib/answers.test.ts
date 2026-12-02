import { describe, expect, it } from "vitest";
import { COMPLETE_MARK, SOLVE_BUTTON_TOOLTIPS, answerProgress, canSubmitAnswer, cutShortPrompt, ordinal, solveShortfall, wouldReopenOnRemove } from "./answers";

const row = (n: number) => ({ id: n, answer: `A${n}`, position: n, feeds_nothing: false, placements: [] });
const p = (answers: number, expected: number, confirmed: boolean) => ({
  answers: Array.from({ length: answers }, (_, i) => row(i + 1)),
  expected_answers: expected,
  expected_answers_confirmed: confirmed,
});

describe("answerProgress", () => {
  it("is null for an untouched puzzle", () => {
    expect(answerProgress(p(0, 1, false))).toBeNull();
  });
  it("is null for an ordinary solved one-answer puzzle", () => {
    expect(answerProgress(p(1, 1, false))).toBeNull();
  });
  it("is null for a complete-marked puzzle (expected 0, no answers)", () => {
    expect(answerProgress(p(0, 0, false))).toBeNull();
  });
  it("marks an unconfirmed count with ?", () => {
    expect(answerProgress(p(1, 2, false))).toBe("1 of 2?");
  });
  it("drops the ? once confirmed", () => {
    expect(answerProgress(p(0, 3, true))).toBe("0 of 3");
  });
  it("shows progress when more answers than expected", () => {
    expect(answerProgress(p(2, 1, false))).toBe("2 of 1?");
  });
});

describe("canSubmitAnswer", () => {
  it("refuses an empty or blank answer in every mode, partial included", () => {
    for (const mode of ["full", "partial", "add"] as const) {
      expect(canSubmitAnswer(mode, "", false)).toBe(false);
      expect(canSubmitAnswer(mode, "   ", false)).toBe(false);
    }
  });
  it("allows a real answer on an open puzzle", () => {
    expect(canSubmitAnswer("full", "KIWI", false)).toBe(true);
    expect(canSubmitAnswer("partial", "KIWI", false)).toBe(true);
    expect(canSubmitAnswer("add", "KIWI", false)).toBe(true);
  });
  it("refuses solve and partial on a solved puzzle, but allows add", () => {
    expect(canSubmitAnswer("full", "KIWI", true)).toBe(false);
    expect(canSubmitAnswer("partial", "KIWI", true)).toBe(false);
    expect(canSubmitAnswer("add", "KIWI", true)).toBe(true);
  });
});

describe("wouldReopenOnRemove", () => {
  const s = (answers: number, expected: number, solved: boolean) => ({ ...p(answers, expected, true), solved });
  it("is true when a solved puzzle would drop below its count", () => {
    expect(wouldReopenOnRemove(s(2, 2, true))).toBe(true);
  });
  it("is true for the last answer of an ordinary solved puzzle", () => {
    expect(wouldReopenOnRemove(s(1, 1, true))).toBe(true);
  });
  it("is false when the answers left still meet the count", () => {
    expect(wouldReopenOnRemove(s(3, 2, true))).toBe(false);
  });
  it("is false on an unsolved puzzle", () => {
    expect(wouldReopenOnRemove(s(2, 3, false))).toBe(false);
  });
  it("is false for a complete-marked puzzle (no answers to take back)", () => {
    expect(wouldReopenOnRemove(s(0, 0, true))).toBe(false);
  });
});

describe("ordinal", () => {
  const cases: [number, string][] = [
    [1, "1st"], [2, "2nd"], [3, "3rd"], [4, "4th"], [10, "10th"],
    [11, "11th"], [12, "12th"], [13, "13th"], [14, "14th"],
    [21, "21st"], [22, "22nd"], [23, "23rd"], [24, "24th"],
    [101, "101st"], [111, "111th"], [112, "112th"], [113, "113th"], [122, "122nd"],
  ];
  for (const [n, text] of cases) {
    it(`${n} -> ${text}`, () => expect(ordinal(n)).toBe(text));
  }
});

describe("cutShortPrompt", () => {
  it("mirrors the bot's !solve cut-short sentence", () => {
    expect(cutShortPrompt(2, 3)).toBe("This puzzle is expecting 3 answers and this would only be the 2nd.");
    expect(cutShortPrompt(1, 4)).toBe("This puzzle is expecting 4 answers and this would only be the 1st.");
  });
});

describe("SOLVE_BUTTON_TOOLTIPS", () => {
  it("pins the solve modal's button tooltips word for word", () => {
    expect(SOLVE_BUTTON_TOOLTIPS).toEqual({
      full: "Add this answer and mark the puzzle solved",
      partial: "Add this answer — more to come (raises a guessed answer count by one if needed)",
      add: "Add this answer — the puzzle solves once the expected count is reached",
    });
  });
});

describe("solveShortfall", () => {
  it("counts the typed answer against a declared count", () => {
    expect(solveShortfall(p(0, 3, true), "CAT")).toEqual({ have: 1, expected: 3 });
    expect(solveShortfall(p(1, 3, true), "CAT")).toEqual({ have: 2, expected: 3 });
  });
  it("is null when this answer reaches the count", () => {
    expect(solveShortfall(p(2, 3, true), "CAT")).toBeNull();
  });
  it("does not count an empty answer", () => {
    expect(solveShortfall(p(2, 3, true), "  ")).toEqual({ have: 2, expected: 3 });
  });
  it("is null for a guessed count", () => {
    expect(solveShortfall(p(0, 3, false), "CAT")).toBeNull();
  });
  it("is null for the ordinary one-answer puzzle", () => {
    expect(solveShortfall(p(0, 1, true), "CAT")).toBeNull();
  });
  it("is null for the completion mark", () => {
    expect(solveShortfall(p(0, 3, true), COMPLETE_MARK)).toBeNull();
  });
});
