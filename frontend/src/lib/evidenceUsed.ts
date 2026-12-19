import type { BoardGroup, EvidenceItem } from "../types";

/** Whether a piece of evidence counts as used. An explicit mark wins; an
 *  unmarked item (`used: null`) follows its target puzzle being solved. */
export function isEvidenceUsed(item: EvidenceItem, solvedIds: ReadonlySet<number>): boolean {
  return item.used ?? (item.target_puzzle_id != null && solvedIds.has(item.target_puzzle_id));
}

/** Ids of every solved puzzle on the board, minis (nested under their parent) included. */
export function solvedPuzzleIds(board: BoardGroup[]): Set<number> {
  const ids = new Set<number>();
  board.forEach((g) => g.puzzles.forEach((p) => {
    if (p.solved) ids.add(p.id);
    (p.mini_puzzles ?? []).forEach((m) => { if (m.solved) ids.add(m.id); });
  }));
  return ids;
}

/** The evidence list with one item's `used` mark replaced (the optimistic write). */
export function withEvidenceUsed(
  items: EvidenceItem[], itemId: number, used: boolean | null,
): EvidenceItem[] {
  return items.map((i) => (i.id === itemId ? { ...i, used } : i));
}
