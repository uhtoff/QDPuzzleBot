import { targetKind } from "./makeTarget";

/** GET /api/tag_groups/<id>/change-type/preview: what may happen to the group's target
 *  when the group becomes a plain Group, and, for a plain group, which puzzle would
 *  become the target. */
export interface ChangeTypePreview {
  target: { id: number; name: string } | null;
  /** False for a group with no Discord category of its own: the puzzle can only be kept. */
  can_delete: boolean;
  target_chat_used: boolean;
  /** A plain group's member with its name, offered as the target; else null. */
  kept: { id: number; name: string } | null;
}

/** Which puzzle a plain group's new target is: the kept one, a new one, or (nothing)
 *  whatever the server would pick, which is the kept one when there is one. */
export type TargetChoice = { kept?: { id: number; name: string }; newTarget?: boolean };

export function chosenTarget(newPicked: boolean, preview: ChangeTypePreview | undefined): TargetChoice {
  if (!preview?.kept) return {};
  return newPicked ? { newTarget: true } : { kept: preview.kept };
}

const kindOf = (type: string): string => targetKind(type) ?? "target puzzle";

/** A choice of target that no longer applies, whatever changed. */
export function choiceChangedMessage(groupName: string): string {
  return `The group ${groupName} has changed since this was asked, so nothing was changed. Try again.`;
}

export function keptMessage(name: string, type: string): string {
  return `${name} is already in this group. Make it the ${kindOf(type)}?`;
}

export function keptOption(name: string, type: string): string {
  return `Make ${name} the ${kindOf(type)}`;
}

export function newOption(type: string): string {
  return `Make a new ${kindOf(type)}`;
}

/** The question while it is not known whether such a puzzle is there. */
export function keptUnknownMessage(groupName: string, type: string, ownCategory: boolean): string {
  return `Make ${groupName} a ${type}? If a puzzle named after the group is already in it and can be the ${
    kindOf(type)}, it is used. Otherwise a new one is made, with a Google sheet and a channel of its own.${
    ownCategory ? " Its general chat stays as it is." : ""}`;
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

/** What a change-type reply says was done. */
export interface ChangeTypeResult {
  deleted?: boolean;
  /** The puzzle a plain group got as its target, and whether it was made for it. */
  target?: { id: number; name: string; new: boolean };
}

/** The success toast. A deletion is claimed only when the server says it happened. */
export function changeTypeToast(
  groupName: string, type: string, deletedName: string | null, data: ChangeTypeResult,
): string {
  const gone = data.deleted === true && deletedName ? ` ${deletedName} was deleted.` : "";
  const used = data.target
    ? data.target.new
      ? ` Its ${kindOf(type)} is a new puzzle, ${data.target.name}.`
      : ` ${data.target.name} is its ${kindOf(type)}.`
    : "";
  return `"${groupName}" is now a ${typeInWords(type)}.${gone}${used}`;
}
