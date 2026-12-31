/** GET /api/tag_groups/<id>/change-type/preview: what may happen to the group's target
 *  when the group becomes a plain Group. */
export interface ChangeTypePreview {
  target: { id: number; name: string } | null;
  /** False for a group with no Discord category of its own: the puzzle can only be kept. */
  can_delete: boolean;
  target_chat_used: boolean;
}

export type OnTarget = "keep" | "delete";

/**
 * What the dialog would send. *deleteId* is the puzzle Delete was picked for (null:
 * not picked). Keep, unless the server says that very puzzle is still the target and
 * may be deleted.
 */
export function chosenOnTarget(deleteId: number | null, preview: ChangeTypePreview | undefined): OnTarget {
  return deleteId !== null && preview?.can_delete === true && preview.target?.id === deleteId
    ? "delete" : "keep";
}

export function keepTargetOption(name: string): string {
  return `Keep ${name} in the group`;
}

export function deleteTargetOption(name: string): string {
  return `Delete ${name}: its chat, sheet and record`;
}

export const CHAT_USED_NOTE = "People have posted in its chat.";

/** Shown once Delete is picked. */
export function deleteTargetWarning(name: string, chatUsed: boolean): string {
  const posted = chatUsed ? " People have posted in its chat, and what they said goes too." : "";
  return `This deletes ${name}: its channel (and chat history), its sheet, and its record.${posted} This can't be undone.`;
}

/** Why Delete is not offered (null when it is). */
export function keepOnlyNote(
  name: string, preview: { data: ChangeTypePreview | undefined; failed: boolean },
): string | null {
  if (preview.data?.can_delete && preview.data.target) return null;
  if (preview.data && !preview.data.target) {
    return `${name} is no longer this group's target, so there is nothing to delete.`;
  }
  if (preview.data) return `${name} can only be kept: the group has no Discord category of its own.`;
  return preview.failed
    ? `Couldn't check whether ${name} can be deleted, so it can only be kept for now.`
    : `Checking whether ${name} can be deleted instead…`;
}

/** The question for a group with a target that becomes a plain Group. */
export function toGroupMessage(groupName: string, ownCategory: boolean): string {
  return `Make ${groupName} a plain group? Its puzzles stay in it, untagged${
    ownCategory ? ", and its general chat stays as it is" : ""}.`;
}

/** The question for a plain group that gets a target. */
export function promoteMessage(groupName: string, type: string, ownCategory: boolean): string {
  return `Make ${groupName} a ${type}? This creates its target puzzle, with a Google sheet and a channel of its own.${
    ownCategory ? " Its general chat stays as it is." : ""}`;
}

/** A group's type as it reads in a sentence. */
export function typeInWords(type: string): string {
  return type === "Group" ? "plain group" : type;
}

/** The success toast. A deletion is claimed only when the server says it happened. */
export function changeTypeToast(
  groupName: string, type: string, deletedName: string | null, data: { deleted?: boolean },
): string {
  const gone = data.deleted === true && deletedName ? ` ${deletedName} was deleted.` : "";
  return `"${groupName}" is now a ${typeInWords(type)}.${gone}`;
}
