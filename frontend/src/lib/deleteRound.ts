import type { BoardGroup } from "../types";
import { fullDeletePuzzleCount } from "../util";
import { targetKind } from "./makeTarget";

function puzzles(n: number): string {
  return `${n} puzzle${n === 1 ? "" : "s"}`;
}

/**
 * Exactly what deleting a group does, with names and counts, for the delete
 * dialog (user, 2026-11-29: "keep its puzzles" read as keeping every puzzle,
 * when the round's own target is deleted too). Mirrors the server's
 * delete_round: keeping the puzzles still deletes the group's own target and
 * its general chat; a full delete keeps shared feeders and other groups'
 * targets. Kept channels move to another group they are in, else the hunt's
 * general category.
 */
export function deleteGroupConsequence(
  group: BoardGroup,
  noun: "round" | "group",
  deleteAll: boolean,
): string {
  const total = group.puzzles.length;
  const moveTo = `their channels move to another ${noun} they're in, or else the hunt's general category`;
  if (deleteAll) {
    const deleted = fullDeletePuzzleCount(group);
    const kept = total - deleted;
    let text =
      `This permanently deletes ${puzzles(deleted)} (their Discord channels, chat history and ` +
      `Google sheet tabs), the ${noun}'s general chat channel if it has one, and its Discord category.`;
    if (kept > 0) {
      text += ` ${kept === 1 ? "1 puzzle" : `${kept} puzzles`} shared with another ${noun}, or ` +
        `another ${noun}'s target, ${kept === 1 ? "is" : "are"} kept; ${moveTo}.`;
    }
    return `${text} This cannot be undone.`;
  }
  const target = group.puzzles.find((p) => p.id === group.target_puzzle_id);
  if (target) {
    const kind = targetKind(group.group_type) ?? "target";
    const others = total - 1;
    return (
      `This permanently deletes the ${noun}'s ${kind} "${target.name}" (its channel, chat ` +
      `history and sheet tab), its general chat channel if it has one, and its Discord category. ` +
      `The other ${puzzles(others)} ${others === 1 ? "is" : "are"} kept with their sheets and ` +
      `channels; ${moveTo}. This cannot be undone.`
    );
  }
  return (
    `This permanently deletes the ${noun}'s general chat channel and its Discord category. ` +
    `Its ${puzzles(total)} ${total === 1 ? "is" : "are"} kept with their sheets and channels; ` +
    `${moveTo}. This cannot be undone.`
  );
}

/** The keep option's label: names how many puzzles survive. */
export function deleteGroupKeepLabel(group: BoardGroup, noun: "round" | "group"): string {
  const Noun = noun[0].toUpperCase() + noun.slice(1);
  const hasTarget = group.puzzles.some((p) => p.id === group.target_puzzle_id);
  const kept = group.puzzles.length - (hasTarget ? 1 : 0);
  return hasTarget
    ? `${Noun} and its ${targetKind(group.group_type) ?? "target"} — keep the other ${puzzles(kept)}`
    : `${Noun} only — keep its ${puzzles(kept)}`;
}
