/**
 * May the hunt's sheet mode (one spreadsheet per puzzle / tabs) still be switched?
 * Mirrors the server (PuzzleService.set_sheet_mode, "sheet_mode_locked"): only while
 * the hunt has no puzzles AND no groups of any type. `groupCount` counts real groups,
 * not the Unassigned Feeders / Feeds Nothing buckets.
 */
export function canSwitchSheetMode(puzzleCount: number, groupCount: number): boolean {
  return puzzleCount === 0 && groupCount === 0;
}

/** The spreadsheet id in a Google Sheets link, or null. */
export function spreadsheetIdOf(url: string | null | undefined): string | null {
  const match = /\/spreadsheets\/d\/([A-Za-z0-9_-]+)/.exec(url ?? "");
  return match ? match[1] : null;
}

/**
 * The sheet links a group's "Open group as a tab group" button opens: one per
 * spreadsheet that is not the hunt's own (its main or solved spreadsheet), at the
 * first puzzle found in it. Decided per puzzle, not from the hunt's sheet mode, so
 * a hunt holding both kinds offers the button for the puzzles that have files.
 * A puzzle that is a tab of the hunt's spreadsheet is left out: opening the same
 * spreadsheet once per tab was never useful, which is why a tabs hunt has no button.
 */
export function ownSheetUrls(
  puzzles: { sheet_url: string | null }[],
  hunt: { sheet_url: string | null; solved_sheet_url: string | null },
): string[] {
  const seen = new Set<string>();
  for (const own of [hunt.sheet_url, hunt.solved_sheet_url]) {
    const id = spreadsheetIdOf(own);
    if (id) seen.add(id);
  }
  const urls: string[] = [];
  for (const p of puzzles) {
    const id = spreadsheetIdOf(p.sheet_url);
    if (!id || !p.sheet_url || seen.has(id)) continue;
    seen.add(id);
    urls.push(p.sheet_url);
  }
  return urls;
}
