import type { GivenAnswer, MiniPuzzle, Puzzle } from "../types";
import { givenCount, isOverfill, type MetaCount } from "./matching";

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
