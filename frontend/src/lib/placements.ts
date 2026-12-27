import type { PuzzleAnswer } from "../types";

export type AnswerState = "assigned" | "excluded" | "unassigned";

/** Mirrors bot/core/placements.py answer_state. The board payload's
 *  placements are already effective, so no edge check is needed here. */
export function answerState(a: Pick<PuzzleAnswer, "placements" | "feeds_nothing">): AnswerState {
  if (a.placements.length > 0) return "assigned";
  return a.feeds_nothing ? "excluded" : "unassigned";
}

/** The answers to render as chips on a card in column `g`: none for a
 *  one-answer puzzle; otherwise only those that belong in that column — placed
 *  on its group, unassigned (Unassigned column), or excluded (Feeds Nothing).
 *  A multi-answer puzzle is one with two or more answers in OR expected (a
 *  partial "1 of 2" shows its one answer). May be empty when its answers sit in
 *  other columns. */
export function chipsFor(
  p: { answers: PuzzleAnswer[]; expected_answers?: number; rounds?: { id: number; is_target_of: boolean }[] },
  g: Parameters<typeof isPlainGroup>[0],
): PuzzleAnswer[] {
  if (p.answers.length < 2 && (p.expected_answers ?? 1) < 2) return [];
  // A meta's card in its own group shows all its answers wherever they are placed: a meta
  // is never in Unassigned, so an unplaced answer would show nowhere (user, 2026-12-09).
  if (p.rounds?.some((r) => r.id === g.tag_group_id && r.is_target_of)) return p.answers;
  if (g.bucket === "feeds_nothing" || g.tag_group_id === -1) return p.answers.filter((a) => answerState(a) === "excluded");
  return p.answers.filter((a) => answerIsHome(a, g));
}

export type ChipDropAction = { kind: "none" } | { kind: "place"; groupCode: string } | { kind: "clear" };

/** What dropping an answer chip on a column should do. A drop on the column the
 *  chip was picked up from is always a no-op (an accidental nudge must not
 *  re-place it). */
export function chipDropAction(
  chip: { placements: number[] },
  sourceColumnId: number,
  target: { tagGroupId: number; groupCode: string | null; hasTarget: boolean; bucket?: BoardBucket },
): ChipDropAction {
  if (target.tagGroupId === sourceColumnId) return { kind: "none" };
  if (target.bucket === "feeds_nothing") return { kind: "none" };
  if (target.groupCode == null) return chip.placements.length > 0 ? { kind: "clear" } : { kind: "none" };
  if (!target.hasTarget) return { kind: "none" };
  if (chip.placements.length === 1 && chip.placements[0] === target.tagGroupId) return { kind: "none" };
  return { kind: "place", groupCode: target.groupCode };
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

/** A real group with no target puzzle: being in one is enough not to be unassigned (user,
 *  2026-12-27). The board sends 0 for "no target". */
export function isPlainGroup(
  g: { tag_group_id: number; bucket?: BoardBucket; target_puzzle_id?: number | null },
): boolean {
  return isRealGroup(g) && g.target_puzzle_id != null && g.target_puzzle_id <= 0;
}

/** Whether an answer "belongs" in this board group: placed on it, (in the
 *  Unassigned bucket) unassigned, (in Feeds Nothing) excluded, or (in a plain
 *  group, whose puzzles are not in Unassigned) placed nowhere. */
export function answerIsHome(
  a: Pick<PuzzleAnswer, "placements" | "feeds_nothing">,
  g: Parameters<typeof isPlainGroup>[0],
): boolean {
  if (isPlainGroup(g)) return answerState(a) === "unassigned";
  if (g.bucket === "feeds_nothing" || g.tag_group_id === -1) return answerState(a) === "excluded";
  if (g.bucket === "unassigned" || g.tag_group_id === 0) return answerState(a) === "unassigned";
  return a.placements.includes(g.tag_group_id);
}

/** Ids of the answers to grey out when a multi-answer puzzle is listed in `g`. */
export function greyedAnswerIds(
  answers: Pick<PuzzleAnswer, "id" | "placements" | "feeds_nothing">[],
  g: Parameters<typeof isPlainGroup>[0],
): Set<number> {
  if (answers.length < 2) return new Set();
  return new Set(answers.filter((a) => !answerIsHome(a, g)).map((a) => a.id));
}
