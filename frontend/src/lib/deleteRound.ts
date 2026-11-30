import type { BoardGroup, Puzzle } from "../types";
import { deletedByFullDelete } from "../util";
import { targetKind } from "./makeTarget";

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

function others(group: BoardGroup): Puzzle[] {
  return group.puzzles.filter((p) => p.id !== group.target_puzzle_id);
}

function target(group: BoardGroup): Puzzle | undefined {
  return group.puzzles.find((p) => p.id === group.target_puzzle_id);
}

/** Members a full delete keeps: shared feeders and other groups' targets. */
function keptByFullDelete(group: BoardGroup): Puzzle[] {
  const gone = new Set(fullDeleted(group).map((p) => p.id));
  return group.puzzles.filter((p) => !gone.has(p.id));
}

/** Why each kept member is kept, as clauses: '"B" is also in another group',
 *  '"M2" and "G" are other groups' metas' (user, 2026-11-30: a metameta's
 *  "delete all" read as deleting its sub-meta). Kinds are grouped in order. */
function keptReasons(kept: Puzzle[]): string {
  const clauses: string[] = [];
  const shared = kept.filter((p) => !p.is_meta);
  if (shared.length > 0) {
    clauses.push(shared.length === 1
      ? `${nameList(shared)} is also in another group`
      : `${nameList(shared)} are also in other groups`);
  }
  const byKind = new Map<string, Puzzle[]>();
  for (const p of kept.filter((k) => k.is_meta)) {
    const kind = p.meta_kind ?? "target";
    byKind.set(kind, [...(byKind.get(kind) ?? []), p]);
  }
  for (const [kind, ps] of byKind) {
    clauses.push(ps.length === 1
      ? `${nameList(ps)} is another group's ${kind}`
      : `${nameList(ps)} are other groups' ${kind}s`);
  }
  return clauses.join("; ");
}

/** What deleting the group removes whatever is chosen. */
function alwaysDeleted(group: BoardGroup): string {
  const t = target(group);
  if (t) return `its ${targetKind(group.group_type) ?? "target"} "${t.name}"`;
  return group.has_category ? "its general chat channel" : "";
}

/**
 * The dialog's heading (user, 2026-11-30: the options didn't answer the
 * question, and hid the puzzles a full delete keeps). It says what always
 * goes, then asks about the other puzzles; when deleting them would remove
 * nothing more (deleteGroupAllLabel is null) it says they're kept, and why.
 */
export function deleteGroupHeading(group: BoardGroup): string {
  const t = target(group);
  const always = alwaysDeleted(group);
  const first = always
    ? `Deleting the group always deletes ${always}.`
    : `This group has no channel or category of its own.`;
  const rest = others(group);
  const n = rest.length;
  if (n === 0) return first;
  const which = t ? (n === 1 ? "its other puzzle" : `its other ${n} puzzles`)
    : (n === 1 ? "its only puzzle" : `its ${n} puzzles`);
  if (extraDeleted(group).length > 0) return `${first} What about ${which}?`;
  const Which = which.charAt(0).toUpperCase() + which.slice(1);
  return `${first} ${Which} ${n === 1 ? "is" : "are"} kept: ${keptReasons(rest)}.`;
}

/**
 * The red warning: only what is destroyed and where kept channels go; the
 * counts and the kept note are in the heading and the option labels. Mirrors
 * the server's delete_round: keeping the puzzles still deletes the group's own
 * target and its general chat; a full delete keeps shared feeders and other
 * groups' targets. Kept channels move to another group they are in, else the
 * hunt's general category.
 */
export function deleteGroupConsequence(
  group: BoardGroup,
  deleteAll: boolean,
): string {
  // A meta made in place (and a chatless group) has no category of its own.
  const category = group.has_category ? ", and its Discord category" : "";
  const chat = `the group's general chat channel if it has one${category}`;
  const t = target(group);
  const gone = deleteAll
    ? [...(t ? [t] : []), ...fullDeleted(group).filter((p) => p.id !== t?.id)]
    : (t ? [t] : []);
  let text: string;
  if (gone.length === 0) {
    text = `This permanently deletes ${chat}.`;
  } else if (!deleteAll) {
    const tMinis = miniCount(gone);
    const withMinis = tMinis > 0 ? `, and its ${minis(tMinis)}` : "";
    text = `This permanently deletes "${gone[0].name}" (its channel, chat history and sheet ` +
      `tab${withMinis}), ${chat}.`;
  } else {
    const what = gone.length === 1
      ? "its channel, chat history and sheet tab"
      : "their channels, chat history and sheet tabs";
    text = `This permanently deletes ${nameList(gone)} (${what}), ${chat}.`;
    const goneMinis = miniCount(gone);
    if (goneMinis > 0) {
      text += ` The ${minis(goneMinis)} of a deleted minimeta ${goneMinis === 1 ? "goes" : "go"} too.`;
    }
  }
  const keptAny = deleteAll ? keptByFullDelete(group).length > 0 : others(group).length > 0;
  if (keptAny) {
    text += ` Kept puzzles' channels move to another group they're in, or else the hunt's ` +
      `general category.`;
  }
  return `${text} This cannot be undone.`;
}

/** The keep option's label. */
export function deleteGroupKeepLabel(group: BoardGroup): string {
  const n = others(group).length;
  return n === 1 ? "Keep it" : n === 2 ? "Keep both" : `Keep all ${n}`;
}

/**
 * The full-delete option's label, counting only what it really deletes and
 * naming what it keeps anyway; null when a full delete would remove nothing
 * more than keeping the puzzles (e.g. a metameta whose other members are all
 * other groups' metas), so the dialog offers only the keep option.
 */
export function deleteGroupAllLabel(group: BoardGroup): string | null {
  const extra = extraDeleted(group).length;
  if (extra === 0) return null;
  const n = others(group).length;
  if (extra === n) return n === 1 ? "Delete it" : n === 2 ? "Delete both" : `Delete all ${n}`;
  const kept = others(group).filter((p) => !deletedByFullDelete(p, group));
  return `Delete ${extra} of them (${keptReasons(kept)}, so ` +
    `${kept.length === 1 ? "it's" : "they're"} kept)`;
}
