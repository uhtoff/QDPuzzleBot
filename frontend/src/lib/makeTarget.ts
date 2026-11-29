import type { BoardGroup, Puzzle } from "../types";

/** The word for a group's target by its stored type; null for a bare Group. */
const KIND: Record<string, string> = {
  Metapuzzle: "meta",
  Capstone: "capstone",
  Runaround: "runaround",
};

export function targetKind(groupType: string | null): string | null {
  return (groupType && KIND[groupType]) || null;
}

/** Each target type's default tag: what every member's tag is reset to when
 * the group gets a target (mirrors TYPE_DEFAULTS in puzzle_service.py). */
const DEFAULT_TAG: Record<string, string> = {
  Metapuzzle: "feeds",
  Capstone: "informs",
  Runaround: "feeds",
};

/**
 * The swap warning: making a different puzzle the target resets every
 * member's tag to the type's default. Null for a bare Group (no target type).
 */
export function tagResetNote(groupName: string, groupType: string | null): string | null {
  const kind = targetKind(groupType);
  const tag = groupType ? DEFAULT_TAG[groupType] : undefined;
  if (!kind || !tag) return null;
  return `Every puzzle in ${groupName} will have its tag reset to ${tag} (the default for a ${kind}).`;
}

/** The type a promote defaults to (a bare Group has none of its own). */
export const DEFAULT_PROMOTE_TYPE = "Metapuzzle";

/** Whether the group already has a target (so the action is a swap). */
export function hasTarget(group: BoardGroup): boolean {
  return (group.target_puzzle_id ?? 0) > 0;
}

/**
 * Whether a card's menu offers "Make this the meta/capstone/runaround": an
 * organiser, in a real group's column, on a member that is not already that
 * group's target and is not a minimeta (a minimeta cannot be a target).
 */
export function canMakeTarget(
  puzzle: Puzzle,
  group: BoardGroup,
  isOrganiser: boolean,
): boolean {
  if (!isOrganiser || group.group_code == null) return false;
  if (puzzle.is_minimeta) return false;
  const here = puzzle.rounds.find((r) => r.group_code === group.group_code);
  return here != null && !here.is_target_of;
}

/** Menu label. A bare Group gets the ellipsis: its modal asks which type. */
export function makeTargetLabel(group: BoardGroup): string {
  const kind = targetKind(group.group_type);
  return kind && hasTarget(group) ? `Make this the ${kind}` : "Make this the meta…";
}
