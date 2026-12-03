/**
 * May the hunt's sheet mode (one spreadsheet per puzzle / tabs) still be switched?
 * Mirrors the server (PuzzleService.set_sheet_mode, "sheet_mode_locked"): only while
 * the hunt has no puzzles AND no groups of any type. `groupCount` counts real groups,
 * not the Unassigned Feeders / Feeds Nothing buckets.
 */
export function canSwitchSheetMode(puzzleCount: number, groupCount: number): boolean {
  return puzzleCount === 0 && groupCount === 0;
}
