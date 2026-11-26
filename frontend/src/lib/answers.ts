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

/**
 * Whether the solve modal may send `text` in `mode`. Every mode needs an
 * answer (an empty Partial used to be a no-op that claimed success), and
 * Solve / Partial are for an open puzzle only; Add works either way.
 */
export function canSubmitAnswer(mode: "full" | "partial" | "change" | "add", text: string, solved: boolean): boolean {
  if (!text.trim()) return false;
  if ((mode === "full" || mode === "partial") && solved) return false;
  return true;
}

/**
 * Whether taking back one answer would reopen a solved puzzle (the count never
 * changes on a remove). Mirrors bot/core/answers.py `would_reopen_on_remove`:
 * a solved puzzle with no answers (the completion mark) has nothing to take back.
 */
export function wouldReopenOnRemove(p: Pick<Puzzle, "solved" | "answers" | "expected_answers">): boolean {
  const have = p.answers.length;
  return p.solved && have > 0 && have - 1 < p.expected_answers;
}
