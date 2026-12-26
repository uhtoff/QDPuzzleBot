/** A hunt's sheet mode: only the default for where NEW sheets go. */
export type SheetMode = "tabs" | "files" | "groups";

/** What the new-hunt forms start on; the server's DEFAULT_SHEET_MODE is the same. */
export const DEFAULT_SHEET_MODE: SheetMode = "groups";

/**
 * The three modes as a form offers them, most used first. The mode can be
 * changed at any time (the server takes any of the three, whatever the hunt
 * holds): sheets that already exist stay where they are.
 */
export const SHEET_MODE_OPTIONS: { value: SheetMode; label: string; description: string }[] = [
  {
    value: "files",
    label: "One spreadsheet per puzzle",
    description: "A Drive folder holds a spreadsheet for each puzzle.",
  },
  {
    value: "groups",
    label: "One spreadsheet per group",
    description:
      "Each group's puzzles are tabs in one spreadsheet. A puzzle with no group waits in the Reference spreadsheet until it is in one.",
  },
  {
    value: "tabs",
    label: "Tabs in one spreadsheet",
    description: "One spreadsheet for the whole hunt, with a tab per puzzle.",
  },
];

/** The label of a mode, as the forms and the Manage view show it. */
export function sheetModeLabel(mode: SheetMode): string {
  return SHEET_MODE_OPTIONS.find((o) => o.value === mode)?.label ?? mode;
}

/** A solved-puzzles spreadsheet can only be asked for, or turned on, in a tabs hunt. */
export function canHaveSolvedSheet(mode: SheetMode): boolean {
  return mode === "tabs";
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
