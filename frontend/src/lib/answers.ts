import type { Puzzle } from "../types";

/**
 * "k of n" progress for a multi-answer puzzle, or null for the ordinary
 * one-answer case (so no "1 of 1" ever shows).
 *
 * Mirrors bot/core/answers.py `answer_progress` exactly: null when
 * expected <= 1 and have <= 1; otherwise "{have} of {expected}", with a
 * trailing "?" while the expected count is only a guess.
 */
export function answerProgress(
  p: Pick<Puzzle, "answers" | "expected_answers" | "expected_answers_confirmed">,
): string | null {
  const have = p.answers.length;
  if (p.expected_answers <= 1 && have <= 1) return null;
  const mark = p.expected_answers_confirmed ? "" : "?";
  return `${have} of ${p.expected_answers}${mark}`;
}
