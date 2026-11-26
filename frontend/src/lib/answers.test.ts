import { describe, expect, it } from "vitest";
import { answerProgress } from "./answers";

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
