import { describe, expect, it } from "vitest";
import { answerProgress, canSubmitAnswer, wouldReopenOnRemove } from "./answers";

const row = (n: number) => ({ id: n, answer: `A${n}`, position: n });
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
