import type { BoardGroup, Puzzle } from "../types";
import { deletedByFullDelete } from "../util";
import { targetKind } from "./makeTarget";

function puzzles(n: number): string {
  return `${n} puzzle${n === 1 ? "" : "s"}`;
}

function minis(n: number): string {
  return `${n} mini-puzzle${n === 1 ? "" : "s"}`;
}

/** Minis are untagged, so they are not in group.puzzles, but the server
 *  deletes the minis of every puzzle it deletes. */
function miniCount(ps: Puzzle[]): number {
  return ps.reduce((n, p) => n + (p.mini_puzzles?.length ?? 0), 0);
}

/** What a full delete removes. `deletedByFullDelete` (util.ts) is the
 *  dashboard's mirror of the server's one rule, `full_delete_puzzles` in
 *  bot/core/puzzle_service.py, which `delete_round` uses: the group's own
 *  target, plus members tagged only to this group that are no group's target. */
function fullDeleted(group: BoardGroup): Puzzle[] {
  return group.puzzles.filter((p) => deletedByFullDelete(p, group));
}

/** Members a full delete removes beyond what keeping the puzzles removes. */
function extraDeleted(group: BoardGroup): Puzzle[] {
  return fullDeleted(group).filter((p) => p.id !== group.target_puzzle_id);
}

function nameList(ps: Puzzle[]): string {
  const names = ps.slice(0, 5).map((p) => `"${p.name}"`);
  if (ps.length > 5) names.push(`${ps.length - 5} more`);
  return names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** Names the members a full delete keeps, and why (user, 2026-11-30: a
 *  metameta's "delete all" read as deleting its sub-meta). */
function keptNote(group: BoardGroup, noun: string): string {
  const gone = new Set(fullDeleted(group).map((p) => p.id));
  const kept = group.puzzles.filter((p) => !gone.has(p.id));
  const shared = kept.filter((p) => !p.is_meta);
  const parts: string[] = [];
  if (shared.length > 0) {
    const one = shared.length === 1;
    parts.push(`${nameList(shared)} ${one ? "is" : "are"} shared with another ${noun}, so ` +
      `${one ? "it's" : "they're"} kept.`);
  }
  for (const p of kept.filter((k) => k.is_meta)) {
    parts.push(`"${p.name}" is another ${noun}'s ${p.meta_kind ?? "target"}, so it's kept.`);
  }
  return parts.join(" ");
}

/** When keeping is the only option, say why deleting the puzzles too is not
 *  offered: the members it would spare anyway. */
function onlyKeep(group: BoardGroup, noun: string): string {
  if (extraDeleted(group).length > 0) return "";
  const note = keptNote(group, noun);
  return note ? ` ${note}` : "";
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
  // A meta made in place (and a chatless group) has no category of its own.
  const category = group.has_category ? ", and its Discord category" : "";
  const moveTo = `their channels move to another ${noun} they're in, or else the hunt's general category`;
  if (deleteAll) {
    const gone = fullDeleted(group);
    const deleted = gone.length;
    const kept = total - deleted;
    let text =
      `This permanently deletes ${puzzles(deleted)} (their Discord channels, chat history and ` +
      `Google sheet tabs), the ${noun}'s general chat channel if it has one${category}.`;
    const goneMinis = miniCount(gone);
    if (goneMinis > 0) {
      text += ` The ${minis(goneMinis)} of a deleted minimeta ${goneMinis === 1 ? "goes" : "go"} too.`;
    }
    if (kept > 0) {
      text += ` ${keptNote(group, noun)} Kept puzzles' channels move to another ${noun} they're ` +
        `in, or else the hunt's general category.`;
    }
    return `${text} This cannot be undone.`;
  }
  const target = group.puzzles.find((p) => p.id === group.target_puzzle_id);
  if (target) {
    const kind = targetKind(group.group_type) ?? "target";
    const others = total - 1;
    const targetMinis = miniCount([target]);
    const withMinis = targetMinis > 0 ? `, and its ${minis(targetMinis)}` : "";
    return (
      `This permanently deletes the ${noun}'s ${kind} "${target.name}" (its channel, chat ` +
      `history and sheet tab${withMinis}), its general chat channel if it has one${category}. ` +
      `The other ${puzzles(others)} ${others === 1 ? "is" : "are"} kept with their sheets and ` +
      `channels; ${moveTo}.${onlyKeep(group, noun)} This cannot be undone.`
    );
  }
  return (
    `This permanently deletes the ${noun}'s general chat channel${group.has_category ? " and its Discord category" : ""}. ` +
    `Its ${puzzles(total)} ${total === 1 ? "is" : "are"} kept with their sheets and channels; ` +
    `${moveTo}.${onlyKeep(group, noun)} This cannot be undone.`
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

/**
 * The full-delete option's label, counting only what it really deletes; null
 * when a full delete would remove nothing more than keeping the puzzles (e.g. a
 * metameta whose other members are all other groups' metas), so the dialog
 * offers only the keep option.
 */
export function deleteGroupAllLabel(group: BoardGroup, noun: "round" | "group"): string | null {
  const Noun = noun[0].toUpperCase() + noun.slice(1);
  const extra = extraDeleted(group).length;
  if (extra === 0) return null;
  const hasTarget = group.puzzles.some((p) => p.id === group.target_puzzle_id);
  return hasTarget
    ? `${Noun}, its ${targetKind(group.group_type) ?? "target"} and ${extra} other puzzle${extra === 1 ? "" : "s"}`
    : `${Noun} and ${puzzles(extra)}`;
}
