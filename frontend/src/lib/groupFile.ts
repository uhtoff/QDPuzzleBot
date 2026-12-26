// A group's file (sheet engine stage 4): the pure rules behind the drawer's
// "where is this sheet" line, the Collect dialog and the Fold dialog.
import type { BoardGroup, Puzzle, PuzzleTagGroup } from "../types";

/**
 * How a group's file is named. One file often holds several groups, so it is
 * named after all of them (user, 2026-12-24): two in full; with more, a narrow
 * place (the puzzle drawer) shows the first two and a count, and a wide one
 * lists them all.
 */
export function fileLabel(names: string[], narrow: boolean): string {
  if (names.length === 0) return "a group's file";
  if (names.length === 1) return `${names[0]}'s file`;
  if (names.length === 2) return `${names[0]} and ${names[1]}'s file`;
  if (narrow) return `${names[0]}, ${names[1]} and ${names.length - 2} more's file`;
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}'s file`;
}

/** Is this puzzle's tab in the file of the group with this id? */
export function inFileOf(puzzle: Pick<Puzzle, "sheet_file">, tagGroupId: number): boolean {
  const place = puzzle.sheet_file;
  return place?.kind === "group" && place.groups.some((g) => g.id === tagGroupId);
}

/**
 * The puzzles whose sheets "Collect this group's sheets" would move: every
 * member with a sheet that is not in the group's file already. Not the target
 * (the group's file is the one its tab is in). Mirrors
 * PuzzleService.collect_candidates.
 */
export function sheetsToCollect(group: BoardGroup): Puzzle[] {
  const target = group.puzzles.find((p) => p.id === group.target_puzzle_id);
  // Before the group has a file, "its file" is its target's own.
  const targetFile = target?.sheet_file?.file_id || null;
  return group.puzzles.filter((p) => {
    if (p.id === group.target_puzzle_id || !p.sheet_file || p.on_solved_sheet) return false;
    if (inFileOf(p, group.tag_group_id)) return false;
    if (targetFile && p.sheet_file.file_id === targetFile) return false;
    // A solved puzzle moves only out of a file of its own.
    if (p.solved && p.sheet_file.kind !== "own") return false;
    // Another group's target, in that group's file, stays there.
    return !p.rounds.some((r) => r.is_target_of && inFileOf(p, r.id));
  });
}

/**
 * Can this group have a file at all? One with a target: its target puzzle must be in a file,
 * not a tab of the hunt's spreadsheet. A plain group (no target) gets a new file of its own,
 * which needs the hunt to have a Drive folder.
 */
export function groupCanHaveFile(group: BoardGroup, hasFolder = true): boolean {
  if (group.file_url) return true;
  if (!group.target_puzzle_id) return hasFolder;
  const target = group.puzzles.find((p) => p.id === group.target_puzzle_id);
  return target?.sheet_file != null && target.sheet_file.kind !== "hunt";
}

/**
 * The puzzles whose sheets a fold of `group` into `destination` carries along:
 * none unless the destination has a file. By default those in files of their
 * own; `movePlaced` adds unsolved ones already placed elsewhere. Mirrors
 * PuzzleService.fold_sheet_candidates.
 */
export function sheetsFoldCarries(group: BoardGroup, destination: BoardGroup, movePlaced: boolean): Puzzle[] {
  if (!destination.file_url) return [];
  return group.puzzles.filter((p) => {
    if (!p.sheet_file || p.on_solved_sheet || inFileOf(p, destination.tag_group_id)) return false;
    if (p.sheet_file.kind === "own") return true;
    return movePlaced && !p.solved;
  });
}

/**
 * The spreadsheets a NEW target puzzle's sheet can be made in instead of a file of its own:
 * one entry per group's file (a file shared by several groups is listed once, named after all
 * of them), with the id of one group that names it to send to the server.
 */
export function sheetChoicesForNewTarget(board: BoardGroup[]): { groupId: number; label: string }[] {
  const seen = new Set<string>();
  const out: { groupId: number; label: string }[] = [];
  for (const g of board) {
    if (!g.file_url || g.bucket != null || seen.has(g.file_url)) continue;
    seen.add(g.file_url);
    const names = g.file_groups && g.file_groups.length > 0 ? g.file_groups : [g.name];
    out.push({ groupId: g.tag_group_id, label: `In ${fileLabel(names, false)}` });
  }
  return out;
}

/** The groups a puzzle's sheet can be moved into: the ones it is tagged into, other than a group it is the target of. */
export function moveTargets(puzzle: Pick<Puzzle, "rounds">): PuzzleTagGroup[] {
  return puzzle.rounds.filter((r) => r.edges.length > 0 && !r.is_target_of);
}
