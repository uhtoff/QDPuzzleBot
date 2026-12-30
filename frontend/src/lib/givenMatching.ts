import type { GivenAnswer, MiniPuzzle, Puzzle } from "../types";
import { givenCount, isOverfill, pinFirst, type MetaCount } from "./matching";
import { compareNames } from "./nameSort";

// Every decision the given-answers panel makes, as pure functions: which rows show, what a tap
// does, what the optimistic list looks like, when a placement is an over-fill. An optimistic
// (not yet saved) given answer has a NEGATIVE id; it cannot be selected or operated on.

export type GivenFilter = "unplaced" | "all" | "feeds_nothing";
export interface GivenRow {
  id: number;
  answer: string;
  length: number;
  on: { id: number; name: string }[];
  feedsNothing: boolean;
  /** A temporary id: not saved yet. */
  pending: boolean;
}

export type GivenOp =
  | { kind: "place"; answerId: number; miniId: number; mode: "add" | "only" }
  | { kind: "remove"; answerId: number; miniId: number }
  | { kind: "clear"; answerId: number }
  | { kind: "feedsNothing"; answerId: number; on: boolean };

export type GivenSelection = { kind: "none" } | { kind: "answer"; id: number } | { kind: "fill"; miniId: number };
export type GivenTap = { kind: "answer"; id: number } | { kind: "mini"; id: number } | { kind: "feedsNothing" } | { kind: "unplace" };

const NONE: GivenSelection = { kind: "none" };
const answersOf = (p: Puzzle): GivenAnswer[] => p.given_answers ?? [];
/** The ids of the puzzle's minis the answer is on, in mini order; ids that are no mini are ignored. */
const onIds = (p: Puzzle, a: GivenAnswer): number[] => {
  const placed = a.placed_on ?? [];
  return p.mini_puzzles.filter((m) => placed.includes(m.id)).map((m) => m.id);
};
const isUnplaced = (p: Puzzle, a: GivenAnswer) => !a.feeds_nothing && onIds(p, a).length === 0;
const findAnswer = (p: Puzzle, id: number) => answersOf(p).find((a) => a.id === id);
const findMini = (p: Puzzle, id: number) => p.mini_puzzles.find((m) => m.id === id);

export type GivenSortCol = "answer" | "len" | "on";
/** null is the list's own order, as the answers were given. */
export type GivenSort = { col: GivenSortCol; dir: "asc" | "desc" } | null;

/** What a click on a heading does: sort by it, reverse it, then back to the list's own order. */
export function nextGivenSort(sort: GivenSort, col: GivenSortCol): GivenSort {
  if (sort?.col !== col) return { col, dir: "asc" };
  return sort.dir === "asc" ? { col, dir: "desc" } : null;
}

/** The rows sorted, with the pinned ones (those on the mini being filled) first. An answer on
 *  no mini goes last when sorting by On, whichever way round. Ties keep the list's order. */
export function sortGivenRows(rows: GivenRow[], sort: GivenSort, pinned?: ReadonlySet<number>): GivenRow[] {
  const sorted = [...rows];
  if (sort) {
    const sign = sort.dir === "asc" ? 1 : -1;
    const onText = (r: GivenRow) => r.on.map((m) => m.name).join(", ");
    sorted.sort((a, b) => {
      if (sort.col === "len") return (a.length - b.length) * sign;
      if (sort.col === "answer") return a.answer.localeCompare(b.answer) * sign;
      if (a.on.length === 0 || b.on.length === 0) return Number(a.on.length === 0) - Number(b.on.length === 0);
      return compareNames(onText(a), onText(b)) * sign;
    });
  }
  return pinFirst(sorted, (r) => r.id, pinned);
}

export function givenRows(p: Puzzle, filter: GivenFilter, find: string): GivenRow[] {
  const needle = find.trim().toLowerCase();
  return [...answersOf(p)]
    .sort((a, b) => a.position - b.position)
    .filter((a) => {
      if (filter === "unplaced" && !isUnplaced(p, a)) return false;
      if (filter === "feeds_nothing" && !a.feeds_nothing) return false;
      return needle === "" || a.answer.toLowerCase().includes(needle);
    })
    .map((a) => ({
      id: a.id,
      answer: a.answer,
      length: a.answer.replace(/\s/g, "").length,
      on: p.mini_puzzles.filter((m) => onIds(p, a).includes(m.id)).map((m) => ({ id: m.id, name: m.name })),
      feedsNothing: a.feeds_nothing,
      pending: a.id < 0,
    }));
}

export function givenTotals(p: Puzzle): { stillNeeded: number; unplaced: number } {
  let stillNeeded = 0;
  for (const m of p.mini_puzzles) {
    const need = givenCount(m, answersOf(p)).need;
    if (need != null && need > 0) stillNeeded += need;
  }
  return { stillNeeded, unplaced: answersOf(p).filter((a) => isUnplaced(p, a)).length };
}

export function givenTap(sel: GivenSelection, tap: GivenTap, p: Puzzle): { sel: GivenSelection; ops: GivenOp[] } {
  const same = { sel, ops: [] as GivenOp[] };
  if (tap.kind === "answer") {
    const a = findAnswer(p, tap.id);
    if (!a || a.id < 0) return same;
    if (sel.kind === "fill") {
      if (!findMini(p, sel.miniId)) return same; // the mini being filled has gone
      const op: GivenOp = onIds(p, a).includes(sel.miniId)
        ? { kind: "remove", answerId: a.id, miniId: sel.miniId }
        : { kind: "place", answerId: a.id, miniId: sel.miniId, mode: "add" };
      return { sel, ops: [op] };
    }
    if (sel.kind === "answer" && sel.id === a.id) return { sel: NONE, ops: [] };
    return { sel: { kind: "answer", id: a.id }, ops: [] };
  }
  if (tap.kind === "mini") {
    if (!findMini(p, tap.id)) return same;
    if (sel.kind === "none") return { sel: { kind: "fill", miniId: tap.id }, ops: [] };
    if (sel.kind === "fill") {
      return sel.miniId === tap.id ? { sel: NONE, ops: [] } : { sel: { kind: "fill", miniId: tap.id }, ops: [] };
    }
    const a = findAnswer(p, sel.id);
    if (!a || a.id < 0) return same;
    const on = onIds(p, a);
    if (on.length === 1 && on[0] === tap.id) return { sel: NONE, ops: [] };
    const mode = on.length === 0 || a.feeds_nothing ? "add" : "only";
    return { sel: NONE, ops: [{ kind: "place", answerId: a.id, miniId: tap.id, mode }] };
  }
  // feedsNothing / unplace act on the selected answer only
  if (sel.kind === "none") return same;
  if (sel.kind === "fill") return { sel: NONE, ops: [] };
  const a = findAnswer(p, sel.id);
  if (!a || a.id < 0) return same;
  if (tap.kind === "feedsNothing") {
    return { sel: NONE, ops: a.feeds_nothing ? [] : [{ kind: "feedsNothing", answerId: a.id, on: true }] };
  }
  if (a.feeds_nothing) return { sel: NONE, ops: [{ kind: "feedsNothing", answerId: a.id, on: false }] };
  return { sel: NONE, ops: onIds(p, a).length > 0 ? [{ kind: "clear", answerId: a.id }] : [] };
}

export function reconcileGivenSelection(sel: GivenSelection, p: Puzzle): GivenSelection {
  if (sel.kind === "answer") return findAnswer(p, sel.id) ? sel : NONE;
  if (sel.kind === "fill") return findMini(p, sel.miniId) ? sel : NONE;
  return sel;
}

/** The optimistic list: new arrays and objects, the input untouched. */
export function applyGivenOps(p: Puzzle, ops: GivenOp[]): { given_answers: GivenAnswer[] } {
  const list: GivenAnswer[] = answersOf(p).map((a) => ({ ...a, placed_on: [...(a.placed_on ?? [])] }));
  const inMiniOrder = (ids: number[]) => p.mini_puzzles.filter((m) => ids.includes(m.id)).map((m) => m.id);
  for (const op of ops) {
    const a = list.find((x) => x.id === op.answerId);
    if (!a || a.id < 0) continue;
    if ((op.kind === "place" || op.kind === "remove") && !findMini(p, op.miniId)) continue;
    switch (op.kind) {
      case "place":
        a.placed_on = op.mode === "only" ? [op.miniId] : inMiniOrder([...(a.placed_on ?? []), op.miniId]);
        a.feeds_nothing = false;
        break;
      case "remove":
        a.placed_on = (a.placed_on ?? []).filter((id) => id !== op.miniId);
        break;
      case "clear":
        a.placed_on = [];
        break;
      case "feedsNothing":
        a.feeds_nothing = op.on;
        if (op.on) a.placed_on = [];
        break;
    }
  }
  return { given_answers: list };
}

export function givenOverfill(p: Puzzle, op: GivenOp): { mini: MiniPuzzle; before: MetaCount } | null {
  if (op.kind !== "place") return null;
  const mini = findMini(p, op.miniId);
  if (!mini) return null;
  const before = givenCount(mini, answersOf(p));
  const after = givenCount(mini, applyGivenOps(p, [op]).given_answers);
  if (after.assigned <= before.assigned) return null;
  return isOverfill(before, after) ? { mini, before } : null;
}

export function givenOverfillPrompt(mini: MiniPuzzle, before: MetaCount, label: string) {
  return {
    title: "Over the expected count",
    message: `${mini.name} expects ${before.expected} given answers and already has ${before.assigned}. Place ${label} there anyway?`,
    confirmLabel: "Place anyway",
  };
}

export function checkGivenExpectedInput(
  text: string,
): { ok: true; count: number | null; guess: boolean } | { ok: false; message: string } {
  const t = text.trim();
  if (t === "") return { ok: true, count: null, guess: false };
  if (/^\d+\??$/.test(t)) {
    const count = parseInt(t, 10);
    if (count >= 1 && count <= 200) return { ok: true, count, guess: t.endsWith("?") };
  }
  return { ok: false, message: "Enter a number from 1 to 200, a number followed by ? for a guess, or leave empty." };
}

export function givenHint(sel: GivenSelection, p: Puzzle): string {
  const s = reconcileGivenSelection(sel, p);
  if (s.kind === "answer") return `Now tap a mini for ${findAnswer(p, s.id)!.answer}.`;
  if (s.kind === "fill") return `Filling ${findMini(p, s.miniId)!.name}: tap answers to add or take off.`;
  return "Tap an answer, then a mini. Or tap a mini to fill it.";
}

/** What the person asked for when the over-fill question opened: a tap (with the selection it
 *  was made in) or an explicit "Also on" add. Kept instead of the ops, so a confirm acts on the
 *  data as it is then, not as it was when the question opened. */
export type GivenPending =
  | { kind: "tap"; sel: GivenSelection; tap: GivenTap }
  | { kind: "add"; answerId: number; miniId: number };

/** The ops a confirmed over-fill sends, worked out on *p* now: the tap re-run (so an answer a
 *  teammate placed meanwhile is moved, not added), or the add rebuilt; nothing when the answer
 *  or the mini has gone (or, for an add, it is already there), and never a take-off. */
export function confirmedOps(pending: GivenPending, p: Puzzle): GivenOp[] {
  if (pending.kind === "tap") {
    // Only a place can have over-filled a mini, so only a place is confirmed: if a teammate's
    // change turned the re-run into a take-off, the answer stays where it is.
    const ops = givenTap(pending.sel, pending.tap, p).ops;
    return ops.every((op) => op.kind === "place") ? ops : [];
  }
  const a = findAnswer(p, pending.answerId);
  if (!a || a.id < 0 || !findMini(p, pending.miniId) || onIds(p, a).includes(pending.miniId)) return [];
  return [{ kind: "place", answerId: a.id, miniId: pending.miniId, mode: "add" }];
}

/** The panel's transient state that Escape (or a teammate's change) can leave stale. Ids, not rows. */
export interface GivenPanelState {
  sel: GivenSelection;
  /** The answer whose ⋯ menu is open. */
  menuFor: number | null;
  /** The phone's bottom sheet for the selected answer. */
  sheetOpen: boolean;
  /** The mini whose expected count is being edited. */
  editingExpect: number | null;
  /** The open over-fill question, if any. */
  pending: GivenPending | null;
  /** The answer the "Also on…" list is open for. */
  alsoFor: number | null;
  /** The answer being edited. */
  editing: number | null;
}

/** The answer and mini an over-fill question is about. */
function pendingIds(pd: GivenPending): { answerId: number | null; miniId: number | null } {
  if (pd.kind === "add") return { answerId: pd.answerId, miniId: pd.miniId };
  const answerId = pd.tap.kind === "answer" ? pd.tap.id : pd.sel.kind === "answer" ? pd.sel.id : null;
  const miniId = pd.tap.kind === "mini" ? pd.tap.id : pd.sel.kind === "fill" ? pd.sel.miniId : null;
  return { answerId, miniId };
}

/** *s* with every piece that no longer matches *p* (or the listed rows) dropped; the same object
 *  when nothing changed. A menu belongs to a listed row, the sheet to a selected answer. */
export function reconcileGivenPanel(s: GivenPanelState, p: Puzzle, visibleRowIds: readonly number[]): GivenPanelState {
  const sel = reconcileGivenSelection(s.sel, p);
  const menuFor = s.menuFor !== null && visibleRowIds.includes(s.menuFor) ? s.menuFor : null;
  const sheetOpen = s.sheetOpen && sel.kind === "answer";
  const editingExpect = s.editingExpect !== null && findMini(p, s.editingExpect) ? s.editingExpect : null;
  const alsoFor = s.alsoFor !== null && findAnswer(p, s.alsoFor) ? s.alsoFor : null;
  const editing = s.editing !== null && findAnswer(p, s.editing) ? s.editing : null;
  let pending = s.pending;
  if (pending) {
    const ids = pendingIds(pending);
    if (ids.answerId === null || ids.miniId === null || !findAnswer(p, ids.answerId) || !findMini(p, ids.miniId)) pending = null;
  }
  if (pending === s.pending && sel === s.sel && menuFor === s.menuFor && sheetOpen === s.sheetOpen && editingExpect === s.editingExpect
    && alsoFor === s.alsoFor && editing === s.editing) return s;
  return { ...s, sel, menuFor, sheetOpen, editingExpect, alsoFor, editing, pending };
}

/** Is the panel holding something on screen that Escape should clear before the dialog closes? */
export function givenPanelBusy(s: GivenPanelState, p: Puzzle, visibleRowIds: readonly number[]): boolean {
  const r = reconcileGivenPanel(s, p, visibleRowIds);
  return r.sel.kind !== "none" || r.menuFor !== null || r.sheetOpen || r.editingExpect !== null
    || r.pending !== null || r.alsoFor !== null || r.editing !== null;
}

/** "Back to unplaced" is offered for a selected answer that is on a mini or flagged. */
export function givenCanUnplace(sel: GivenSelection, p: Puzzle): boolean {
  const s = reconcileGivenSelection(sel, p);
  if (s.kind !== "answer") return false;
  const a = findAnswer(p, s.id)!;
  return a.feeds_nothing || onIds(p, a).length > 0;
}

/** The minis "Also on…" offers for an answer: those it is not on, in mini order; none unless it
 *  is a saved answer already on at least one mini (else a plain tap does the same). */
export function givenAlsoOnMinis(p: Puzzle, answerId: number): MiniPuzzle[] {
  const a = findAnswer(p, answerId);
  if (!a || a.id < 0) return [];
  const on = onIds(p, a);
  if (on.length === 0) return [];
  return p.mini_puzzles.filter((m) => !on.includes(m.id));
}

/** Would saving this expected count change nothing on *mini*? */
export function givenExpectUnchanged(mini: MiniPuzzle, parsed: { count: number | null; guess: boolean }): boolean {
  const c = givenCount(mini, []);
  if (parsed.count !== c.expected) return false;
  return parsed.count === null || parsed.guess === !c.confirmed;
}
