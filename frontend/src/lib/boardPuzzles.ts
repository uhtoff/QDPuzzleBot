import type { BoardGroup, Puzzle } from "../types";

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

/** Target options for one clue. Minis are nested under their parent, so they are
 *  never listed; the one more thing to leave out is the parent of the clue's own
 *  source when that source is a mini, because a mini's clue already counts as its
 *  parent's. */
export function evidenceTargetOptions(
  board: BoardGroup[],
  sourcePuzzleId: number | null,
): { value: string; label: string }[] {
  const all = puzzlesById(board);
  const parent =
    sourcePuzzleId == null
      ? undefined
      : Array.from(all.values()).find((p) =>
          (p.mini_puzzles ?? []).some((m) => m.id === sourcePuzzleId));
  return puzzleOptions(board).filter((o) => Number(o.value) !== parent?.id);
}
