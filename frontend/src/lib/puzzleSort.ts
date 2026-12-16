// The order of the "By group" and "All puzzles" lists: the usual order, or a
// column the viewer picked. Lives in lib/ (not util.ts) so it is unit-testable
// without Mantine; util.ts re-exports sortPuzzles.
import type { Puzzle } from "../types";
import { compareNames } from "./nameSort";
import { priorityRank } from "./priority";
import { latestActivity } from "./sparkline";
import { foldForSearch } from "./searchText";

export type SortColumn = "name" | "solution" | "len" | "status" | "priority" | "type" | "activity";
export type SortDir = "asc" | "desc";
/** `null` is the usual order. */
export type PuzzleSort = { column: SortColumn; dir: SortDir } | null;

export const SORT_COLUMNS: { value: SortColumn; label: string }[] = [
  { value: "name", label: "Puzzle" },
  { value: "solution", label: "Solution" },
  { value: "len", label: "Len" },
  { value: "status", label: "Status" },
  { value: "priority", label: "Priority" },
  { value: "type", label: "Type" },
  { value: "activity", label: "Activity" },
];

/** Live chat stamps off the activity stream, by channel id. */
export type LiveStamps = Record<string, { at: string } | undefined>;

/** A heading click: ascending, then descending, then back to the usual order. */
export function nextSort(current: PuzzleSort, column: SortColumn): PuzzleSort {
  if (!current || current.column !== column) return { column, dir: "asc" };
  return current.dir === "asc" ? { column, dir: "desc" } : null;
}

const META_KIND_RANK: Record<string, number> = {
  runaround: 0,
  metameta: 1,
  meta: 2,
  capstone: 3,
};

function metaKindRank(p: Puzzle): number {
  if (!p.meta_kind) return 4;
  return META_KIND_RANK[p.meta_kind] ?? 4;
}

// Workflow order over everything that can be stored in puzzles.status
// (bot/core/constants.py ALL_STATUS_VALUES). Anything else ranks after these.
const STATUS_RANK: Record<string, number> = {
  unstarted: 0,
  unsolved: 1,
  "in progress": 2,
  "partially solved": 3,
  stuck: 4,
  "needs extraction": 5,
  "needs submission": 6,
  solved: 7,
  backsolved: 8,
};
const UNKNOWN_STATUS_RANK = 9;

const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });

function compareText(a: string, b: string): number {
  return collator.compare(foldForSearch(a), foldForSearch(b)) || collator.compare(a, b);
}

function lettersAndDigits(s: string): number {
  return (s.match(/[\p{L}\p{N}]/gu) ?? []).length;
}

/** The column's value for one puzzle, or null when blank (blanks sort last). */
function columnValue(p: Puzzle, column: SortColumn, live?: LiveStamps): string | number | null {
  switch (column) {
    case "name":
      return p.name || null;
    case "solution":
      return p.solution || null;
    case "len":
      return p.solution ? lettersAndDigits(p.solution) : null;
    case "status":
      return p.status || null;
    case "priority":
      return p.priority ? priorityRank(p.priority) : null;
    case "type":
      return p.puzzle_type || null;
    case "activity": {
      // The same stamp the Activity column shows ("5m ago"). Ascending follows
      // that shown age, so it puts the most recent first.
      const liveAt = p.channel_id ? live?.[p.channel_id]?.at : undefined;
      const at = latestActivity(liveAt, p.last_activity?.at, p.activity?.last_sheet_edit_at);
      const ms = at ? Date.parse(at) : NaN;
      return Number.isNaN(ms) ? null : -ms;
    }
  }
}

function compareColumn(a: Puzzle, b: Puzzle, column: SortColumn, live?: LiveStamps): number {
  const av = columnValue(a, column, live);
  const bv = columnValue(b, column, live);
  if (av == null || bv == null) return 0; // blanks are placed before direction applies
  if (column === "status") {
    const as = String(av).toLowerCase();
    const bs = String(bv).toLowerCase();
    const rd = (STATUS_RANK[as] ?? UNKNOWN_STATUS_RANK) - (STATUS_RANK[bs] ?? UNKNOWN_STATUS_RANK);
    return rd || compareText(as, bs);
  }
  if (typeof av === "number" && typeof bv === "number") return av - bv;
  if (column === "name") return compareNames(String(av), String(bv));
  return compareText(String(av), String(bv));
}

function usualOrder(a: Puzzle, b: Puzzle): number {
  if (a.solved !== b.solved) return a.solved ? 1 : -1;
  const pd = priorityRank(a.priority) - priorityRank(b.priority);
  if (pd !== 0) return pd;
  const md = metaKindRank(a) - metaKindRank(b);
  if (md !== 0) return md;
  return a.id - b.id;
}

/** `groupCode` pins that group's target puzzle to the top; `sort` picks a
 *  column, with the usual order breaking ties; `live` feeds the Activity sort. */
export function sortPuzzles(
  puzzles: Puzzle[],
  groupCode?: string | null,
  sort?: PuzzleSort,
  live?: LiveStamps,
): Puzzle[] {
  return [...puzzles].sort((a, b) => {
    if (groupCode != null) {
      const aT = a.rounds.some((r) => r.group_code === groupCode && r.is_target_of);
      const bT = b.rounds.some((r) => r.group_code === groupCode && r.is_target_of);
      if (aT !== bT) return aT ? -1 : 1;
    }
    if (sort) {
      const aBlank = columnValue(a, sort.column, live) == null;
      const bBlank = columnValue(b, sort.column, live) == null;
      if (aBlank !== bBlank) return aBlank ? 1 : -1;
      const cd = compareColumn(a, b, sort.column, live);
      if (cd !== 0) return sort.dir === "asc" ? cd : -cd;
    }
    return usualOrder(a, b);
  });
}
