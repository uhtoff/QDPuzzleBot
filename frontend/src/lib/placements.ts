import type { PuzzleAnswer } from "../types";

export type AnswerState = "assigned" | "excluded" | "unassigned";

/** Mirrors bot/core/placements.py answer_state. The board payload's
 *  placements are already effective, so no edge check is needed here. */
export function answerState(a: Pick<PuzzleAnswer, "placements" | "no_meta">): AnswerState {
  if (a.placements.length > 0) return "assigned";
  return a.no_meta ? "excluded" : "unassigned";
}

/** The answers to render as chips on a card: none for a one-answer puzzle;
 *  in the Unassigned column only the ones that are actually unassigned. */
export function chipsFor(p: { answers: PuzzleAnswer[] }, inUnassignedColumn: boolean): PuzzleAnswer[] {
  if (p.answers.length < 2) return [];
  return inUnassignedColumn ? p.answers.filter((a) => answerState(a) === "unassigned") : p.answers;
}
