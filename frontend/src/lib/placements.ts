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

/** Codes of the groups an answer can be placed on: those with a metapuzzle
 *  target (target_puzzle_id > 0). A targetless group has nothing to feed, and
 *  the server rejects it with `no_target`. */
export function answerTargetCodes(
  board: { group_code: string | null; target_puzzle_id: number | null }[],
): Set<string> {
  return new Set(
    board
      .filter((g) => g.group_code != null && (g.target_puzzle_id ?? 0) > 0)
      .map((g) => g.group_code as string),
  );
}

export type BoardBucket = "unassigned" | "feeds_nothing" | null;

/** A real group: not one of the Unassigned / Feeds Nothing buckets (ids 0 and -1). */
export function isRealGroup(g: { tag_group_id: number; bucket?: BoardBucket }): boolean {
  if (g.bucket != null) return false;
  return g.tag_group_id > 0;
}

/** Whether an answer "belongs" in this board group: placed on it, or (in the
 *  Unassigned bucket) unassigned. Nothing is home in Feeds Nothing. */
export function answerIsHome(
  a: Pick<PuzzleAnswer, "placements" | "no_meta">,
  g: { tag_group_id: number; bucket?: BoardBucket },
): boolean {
  if (g.bucket === "feeds_nothing" || g.tag_group_id === -1) return false;
  if (g.bucket === "unassigned" || g.tag_group_id === 0) return answerState(a) === "unassigned";
  return a.placements.includes(g.tag_group_id);
}

/** Ids of the answers to grey out when a multi-answer puzzle is listed in `g`. */
export function greyedAnswerIds(
  answers: Pick<PuzzleAnswer, "id" | "placements" | "no_meta">[],
  g: { tag_group_id: number; bucket?: BoardBucket },
): Set<number> {
  if (answers.length < 2) return new Set();
  return new Set(answers.filter((a) => !answerIsHome(a, g)).map((a) => a.id));
}
