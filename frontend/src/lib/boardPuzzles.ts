import type { BoardGroup, Puzzle } from "../types";
import { sortPuzzles } from "./puzzleSort";

/** Every puzzle on the board, deduplicated by id. A puzzle tagged into
 *  several groups appears once. */
export function puzzlesById(board: BoardGroup[]): Map<number, Puzzle> {
  const byId = new Map<number, Puzzle>();
  board.forEach((g) => g.puzzles.forEach((p) => byId.set(p.id, p)));
  return byId;
}

/** Select options for every puzzle on the board, deduplicated, in board
 *  order. Callers wanting alphabetical order sort the result. */
export function puzzleOptions(board: BoardGroup[]): { value: string; label: string }[] {
  return Array.from(puzzlesById(board).values()).map((p) => ({
    value: String(p.id),
    label: p.name,
  }));
}

/** Where a puzzle sits in the evidence target list: a clue is most often for a
 *  capstone, then for some other target puzzle, and least often for a feeder. */
function evidenceTargetRank(p: Puzzle): number {
  if (p.meta_kind === "capstone") return 0;
  return p.is_meta ? 1 : 2;
}

/** Target options for one clue: capstones, then other target puzzles, then
 *  feeders, each in the usual order (sortPuzzles). Minis are nested under their
 *  parent, so they are never listed; the one more thing to leave out is the
 *  parent of the clue's own source when that source is a mini, because a mini's
 *  clue already counts as its parent's. */
export function evidenceTargetOptions(
  board: BoardGroup[],
  sourcePuzzleId: number | null,
): { value: string; label: string }[] {
  const all = Array.from(puzzlesById(board).values());
  const parent =
    sourcePuzzleId == null
      ? undefined
      : all.find((p) => (p.mini_puzzles ?? []).some((m) => m.id === sourcePuzzleId));
  return sortPuzzles(all.filter((p) => p.id !== parent?.id))
    .sort((a, b) => evidenceTargetRank(a) - evidenceTargetRank(b))
    .map((p) => ({ value: String(p.id), label: p.name }));
}
