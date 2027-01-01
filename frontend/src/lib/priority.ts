import type { PriorityInfo } from "../types";

/**
 * Ordering and badge colour for a priority, and what the picker may offer.
 *
 * Lives here rather than in util.ts so it is unit-testable without Mantine —
 * the same split statusTone and statusLabel already use; util.ts re-exports.
 *
 * The vocabulary is bot/core/constants.py's PRIORITIES — ["low", "medium",
 * "high", "very high"] — stored canonically lowercase since migration 041, and
 * offered verbatim by the dashboard picker (PuzzleEditCells.PRIORITY_OPTIONS).
 * Every one of the four is listed here EXPLICITLY. The table used to hold only
 * {high, low} and let the rest fall through a `?? medium` default, which
 * silently collapsed "very high" onto "medium": the one value whose whole point
 * is to outrank "high" sorted below it, and rendered in the same calm blue.
 * A default is the wrong home for a value that is in the vocabulary.
 */
const PRIORITY_RANK: Record<string, number> = {
  "very high": 0,
  high: 1,
  medium: 2,
  low: 3,
  // Shown on a solved puzzle, never picked (bot/core/priority.py): the least needed.
  solved: 4,
};

// Where a value outside PRIORITIES lands. Kept deliberately, and kept equal to
// "medium": rows predating migration 041 can hold spellings this table does not
// know (creation wrote "Normal" for years), and a stranger belongs in the middle
// rather than jumping the queue or sinking below "low".
const UNKNOWN_PRIORITY_RANK = PRIORITY_RANK.medium;

// Behind every set priority, "low" included — no priority is not a low one.
const UNSET_PRIORITY_RANK = 5;

/** Sort key for a stored priority: most urgent first, unset last. */
export function priorityRank(priority: string | null): number {
  if (!priority) return UNSET_PRIORITY_RANK;
  return PRIORITY_RANK[priority.toLowerCase()] ?? UNKNOWN_PRIORITY_RANK;
}

const PRIORITY_COLOR: Record<string, string> = {
  // "very high" shares the red band with "high": both are urgent, and the badge
  // label already distinguishes them. What it must never do is read as calm.
  "very high": "red",
  high: "red",
  medium: "blue",
  low: "gray",
  solved: "gray",
};

// Same reasoning as UNKNOWN_PRIORITY_RANK: an unrecognised or unset priority
// renders as medium.
const UNKNOWN_PRIORITY_COLOR = PRIORITY_COLOR.medium;

/** Mantine badge colour for a stored priority. */
export function priorityColor(priority: string | null): string {
  if (!priority) return UNKNOWN_PRIORITY_COLOR;
  return PRIORITY_COLOR[priority.toLowerCase()] ?? UNKNOWN_PRIORITY_COLOR;
}

/** What a person can pick, as stored. */
export const PRIORITY_OPTIONS = ["low", "medium", "high", "very high"];

/** Sent in place of a priority to forget what was set and follow again. */
export const FOLLOW_PRIORITY = "follow";

/** True when *option* is below what the puzzle feeds, so the server would refuse it. */
export function isTooLow(option: string, info?: PriorityInfo | null): boolean {
  return !!info?.floor && priorityRank(option) > priorityRank(info.floor);
}

interface Prioritised {
  priority?: string | null;
  priority_info?: PriorityInfo | null;
}
interface PuzzleLike extends Prioritised {
  id: number;
  mini_puzzles?: PuzzleLike[];
}
interface GroupLike extends Prioritised {
  tag_group_id: number;
  target_puzzle_id?: number | null;
  puzzles: PuzzleLike[];
}

/** The board with a picked priority shown at once, before the server answers: on
 *  the puzzle wherever it is listed and on the groups it is the target of, or on a
 *  plain group. What follows it changes when the board is read again. */
export function withPriorityApplied<G extends GroupLike>(
  board: G[], on: { puzzleId: number } | { groupId: number }, value: string,
): G[] {
  const groupId = "groupId" in on ? on.groupId : null;
  const puzzleId = "puzzleId" in on
    ? on.puzzleId
    : board.find((g) => g.tag_group_id === groupId)?.target_puzzle_id || null;
  function set<T extends Prioritised>(it: T): T {
    const follow = value === FOLLOW_PRIORITY;
    const info = it.priority_info;
    return {
      ...it,
      priority: follow ? (info?.unset ?? it.priority) : value,
      ...(info ? { priority_info: { ...info, own: follow ? null : value } } : {}),
    };
  }
  const apply = (p: PuzzleLike): PuzzleLike => {
    const hit = p.id === puzzleId ? set(p) : p;
    return p.mini_puzzles?.some((m) => m.id === puzzleId)
      ? { ...hit, mini_puzzles: p.mini_puzzles.map(apply) }
      : hit;
  };
  return board.map((g) => {
    const hit = puzzleId ? g.target_puzzle_id === puzzleId : g.tag_group_id === groupId;
    return { ...(hit ? set(g) : g), puzzles: puzzleId ? g.puzzles.map(apply) : g.puzzles };
  });
}
