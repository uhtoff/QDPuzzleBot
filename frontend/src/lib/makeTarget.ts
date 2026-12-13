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

/**
 * The swap note: making a different puzzle the target moves only the target;
 * every other puzzle keeps its tag (the dashboard swap never changes the
 * type, which is the only thing that resets them). Null for a bare Group.
 */
export function swapTagNote(groupName: string, groupType: string | null): string | null {
  const kind = targetKind(groupType);
  if (!kind) return null;
  return `The other puzzles in ${groupName} keep their tags; only the ${kind} moves.`;
}

/**
 * The swap's confirm button: deleting the old target says so, naming it,
 * because it is the one choice that cannot be undone.
 */
export function makeTargetConfirmLabel(
  oldTarget: "keep" | "remove" | "delete",
  oldName: string,
  kind: string,
): string {
  return oldTarget === "delete" ? `Delete ${oldName} and make this the ${kind}` : "Confirm";
}

/**
 * The success toast after make-target. The server's delete outcome drives the
 * deletion wording: "deleted" is only claimed when the server says so; a failed
 * delete is returned as a separate warning (its note says how to retry).
 */
export function makeTargetToast(
  puzzleName: string,
  groupName: string,
  kind: string,
  data: { deleted?: boolean; delete_note?: string },
): { message: string; deleteWarning: string | null } {
  let message = `"${puzzleName}" is now the ${kind} of "${groupName}".`;
  if (data.deleted === true && data.delete_note) message += ` ${data.delete_note}`;
  const deleteWarning = data.deleted === false ? (data.delete_note ?? null) : null;
  return { message, deleteWarning };
}

/** The type a promote defaults to (a bare Group has none of its own). */
export const DEFAULT_PROMOTE_TYPE = "Metapuzzle";

/**
 * The type the make-target dialog preselects on a group with no target: its
 * stored type when it has one (a typed group left targetless by a failed
 * swap; picking Metapuzzle there would retype it and re-tag every member),
 * else DEFAULT_PROMOTE_TYPE for a bare Group.
 */
export function promoteDefaultType(group: BoardGroup): string {
  return targetKind(group.group_type) ? (group.group_type as string) : DEFAULT_PROMOTE_TYPE;
}

/** Whether the group already has a target (so the action is a swap). */
export function hasTarget(group: BoardGroup): boolean {
  return (group.target_puzzle_id ?? 0) > 0;
}

/**
 * Whether a card's menu offers "Make this the meta/capstone/runaround": an
 * organiser, in a real group's column, on a member that is not already that
 * group's target. A puzzle with minis may be one (its minis follow it); a mini
 * has no card, so it is never asked.
 */
export function canMakeTarget(
  puzzle: Puzzle,
  group: BoardGroup,
  isOrganiser: boolean,
): boolean {
  if (!isOrganiser || group.group_code == null) return false;
  const here = puzzle.rounds.find((r) => r.group_code === group.group_code);
  return here != null && !here.is_target_of;
}

/** Menu label. A bare Group gets the ellipsis: its modal asks which type. */
export function makeTargetLabel(group: BoardGroup): string {
  const kind = targetKind(group.group_type);
  return kind && hasTarget(group) ? `Make this the ${kind}` : "Make this the meta…";
}

/**
 * What the make-target dialog does on a refused request. `target_changed`
 * (the group's target moved while the dialog was open) closes it, since its
 * choices are stale, and the board is re-read so reopening shows the current
 * target; the toast invites trying again. Any other error keeps the dialog
 * open with the server's message.
 */
export function makeTargetErrorOutcome(
  slug: string | undefined,
  message: string,
  groupName: string,
): { close: boolean; message: string } {
  if (slug === "target_changed") {
    return {
      close: true,
      message: `${groupName}'s target changed while this was open — reopen the menu to try again.`,
    };
  }
  return { close: false, message };
}
