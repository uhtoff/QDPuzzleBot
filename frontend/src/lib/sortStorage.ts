// Remembers each puzzle list's sort (By group, All puzzles) per hunt, in this
// browser, like filterStorage. Anything unreadable is the usual order.
import { SORT_COLUMNS, type PuzzleSort } from "./puzzleSort";

export type SortView = "board" | "all";

const key = (uid: string, view: SortView) => `puzzbot.boardSort.${uid}.${view}`;

export function parseStoredSort(raw: string | null): PuzzleSort {
  if (!raw) return null;
  try {
    const o: unknown = JSON.parse(raw);
    if (!o || typeof o !== "object") return null;
    const r = o as Record<string, unknown>;
    const column = SORT_COLUMNS.find((c) => c.value === r.column)?.value;
    if (!column || (r.dir !== "asc" && r.dir !== "desc")) return null;
    return { column, dir: r.dir };
  } catch {
    return null;
  }
}

export function serialiseSort(s: PuzzleSort): string {
  return JSON.stringify(s);
}

// Storage can be missing or throw (private windows, blocked site data); the
// board must work regardless, so every access is guarded.
export function loadSort(uid: string | undefined, view: SortView): PuzzleSort {
  if (!uid) return null;
  try {
    return parseStoredSort(window.localStorage.getItem(key(uid, view)));
  } catch {
    return null;
  }
}

export function saveSort(uid: string | undefined, view: SortView, s: PuzzleSort): void {
  if (!uid) return;
  try {
    window.localStorage.setItem(key(uid, view), serialiseSort(s));
  } catch {
    /* not kept; nothing else depends on it */
  }
}
