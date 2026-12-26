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

/** The mark a no-text solve records. Mirrors bot/core/constants.py `COMPLETE_MARK`. */
export const COMPLETE_MARK = "✅";

/**
 * {have, expected} when a full solve with `text` would fall short of a declared
 * count (confirmed and above one), `have` counting this answer; else null.
 * Mirrors bot/core/answers.py `solve_shortfall`, so the solve window can ask
 * before sending. The server still refuses when this board was stale.
 */
export function solveShortfall(
  p: Pick<Puzzle, "answers" | "expected_answers" | "expected_answers_confirmed">,
  text: string,
): { have: number; expected: number } | null {
  const typed = text.trim();
  if (!p.expected_answers_confirmed || p.expected_answers <= 1 || typed === COMPLETE_MARK) return null;
  const have = p.answers.length + (typed ? 1 : 0);
  return have < p.expected_answers ? { have, expected: p.expected_answers } : null;
}

/** English ordinal: 1st 2nd 3rd 4th … 11th 12th 13th … 21st. Mirrors bot/core/answers.py `ordinal`. */
export function ordinal(n: number): string {
  const tens = n % 100;
  const suffix = tens >= 11 && tens <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${n}${suffix}`;
}

/**
 * The cut-short prompt: a solve would leave `have` answers (counting this one)
 * against a declared `expected`. Mirrors the bot's !solve prompt word for word.
 */
export function cutShortPrompt(have: number, expected: number): string {
  return `This puzzle is expecting ${expected} answers and this would only be the ${ordinal(have)}.`;
}

/** Tooltips on the solve modal's Solve / Partial / Add answer buttons. */
/** The solve window's Backsolved tick (mirrors `!backsolve`). */
export const BACKSOLVED_TOOLTIP =
  "Solve records this as backsolved: the answer was worked out from where it is used, not from the puzzle";

export const SOLVE_BUTTON_TOOLTIPS = {
  full: "Add this answer and mark the puzzle solved",
  partial: "Add this answer — more to come (raises a guessed answer count by one if needed)",
  add: "Add this answer — the puzzle solves once the expected count is reached",
} as const;
