import type { BoardGroup, Puzzle, PuzzleAnswer, PuzzleTagGroup } from "../types";
import { answerState } from "./placements";

// TypeScript mirror of bot/core/matching.py (the counting rule), adapted to the
// board payload: placements are already effective, and a round carries its own
// edges. See the stage 4 design, "The counting rule".

export interface MetaCount {
  groupId: number;
  assigned: number;
  pending: number;
  expected: number | null;
  confirmed: boolean;
  /** null when expected is unknown; negative = over-filled. */
  need: number | null;
}

const isTarget = (p: Puzzle) => p.rounds.some((r) => r.is_target_of);
const isFeeder = (p: Puzzle) => !isTarget(p);
const feedsRound = (p: Puzzle, groupId: number) => p.rounds.some((r) => r.id === groupId && r.edges.includes("feeds"));
/** Feeds rounds that are metas (have a group code, hence a target). */
const metaFeedIds = (p: Puzzle) =>
  p.rounds.filter((r) => r.group_code != null && r.edges.includes("feeds")).map((r) => r.id);

/** Every puzzle on the board once (a puzzle appears in each group it belongs to). */
export function panelPuzzles(board: BoardGroup[]): Puzzle[] {
  const seen = new Set<number>();
  const out: Puzzle[] = [];
  for (const g of board) {
    for (const p of g.puzzles) {
      if (seen.has(p.id)) continue;
      seen.add(p.id);
      out.push(p);
    }
  }
  return out;
}

function isMetameta(g: BoardGroup, puzzles: Puzzle[]): boolean {
  const members = puzzles.filter((p) => feedsRound(p, g.tag_group_id));
  return members.length > 0 && members.every(isTarget);
}

/** Groups with a target that are not metametas, in board order. */
export function listedMetas(board: BoardGroup[], puzzles: Puzzle[]): BoardGroup[] {
  return board.filter(
    (g) =>
      g.bucket == null &&
      g.tag_group_id > 0 &&
      g.group_type === "Metapuzzle" &&
      (g.target_puzzle_id ?? 0) > 0 &&
      !isMetameta(g, puzzles),
  );
}

export function groupCount(g: BoardGroup, puzzles: Puzzle[]): MetaCount {
  let assigned = 0;
  let pending = 0;
  for (const p of puzzles) {
    if (!isFeeder(p)) continue;
    const placedHere = p.answers.filter((a) => a.placements.includes(g.tag_group_id)).length;
    assigned += placedHere;
    if (feedsRound(p, g.tag_group_id) && !p.solved && placedHere === 0) pending += 1;
  }
  const expected = g.expected_feeding_answers ?? null;
  return {
    groupId: g.tag_group_id,
    assigned,
    pending,
    expected,
    confirmed: g.expected_feeding_answers_confirmed ?? true,
    need: expected == null ? null : expected - assigned - pending,
  };
}

export function huntTotals(board: BoardGroup[], puzzles: Puzzle[]): { stillNeeded: number; unassigned: number } {
  let stillNeeded = 0;
  for (const g of listedMetas(board, puzzles)) {
    const need = groupCount(g, puzzles).need;
    if (need != null && need > 0) stillNeeded += need;
  }
  const unassigned = allRows(puzzles).filter((r) => r.state === "unassigned").length;
  return { stillNeeded, unassigned };
}

/** Confirmed count, now over, and worse than before. */
export function isOverfill(before: MetaCount, after: MetaCount): boolean {
  if (!after.confirmed || before.need == null || after.need == null) return false;
  return after.need < 0 && after.need < before.need;
}

/** The shared over-fill confirm copy (panel taps and board drops). */
export function overfillPrompt(meta: BoardGroup, before: MetaCount, label: string) {
  return {
    title: "Over the expected count",
    message: `${meta.name} expects ${before.expected} answers and already has ${before.assigned + before.pending}. Place ${label} there anyway?`,
    confirmLabel: "Place anyway",
  };
}

/** For a board drop of `op` onto group `groupId`: the listed meta and its count before, when the
 *  drop over-fills it; null otherwise (not a listed meta, or no over-fill). */
export function overfillFor(
  board: BoardGroup[],
  puzzles: Puzzle[],
  groupId: number,
  op: PendingOp,
): { meta: BoardGroup; before: MetaCount } | null {
  const meta = listedMetas(board, puzzles).find((g) => g.tag_group_id === groupId);
  if (!meta) return null;
  const before = groupCount(meta, puzzles);
  const after = groupCount(meta, applyPending(puzzles, board, [op]));
  return isOverfill(before, after) ? { meta, before } : null;
}

export function formatExpected(c: MetaCount): string {
  if (c.expected == null) return "–";
  return c.confirmed ? String(c.expected) : `${c.expected}?`;
}

export function formatNeed(c: MetaCount): string {
  if (c.need == null) return "";
  const text = c.need < 0 ? `${-c.need} over` : String(c.need);
  return c.confirmed ? text : `${text}?`;
}

// ---- pending operations ----

export type PendingOp =
  | { kind: "place"; puzzleId: number; answerId: number; groupId: number; groupCode: string; mode: "add" | "only" }
  | { kind: "clearAnswer"; puzzleId: number; answerId: number }
  | { kind: "feedsNothing"; puzzleId: number; answerId: number | null; on: boolean }
  | { kind: "retag"; puzzleId: number; groupId: number; groupCode: string; mode: "add" | "move" | "remove" };

function feedsRoundFor(board: BoardGroup[], groupId: number): PuzzleTagGroup | null {
  const g = board.find((b) => b.tag_group_id === groupId);
  if (!g) return null;
  return { id: g.tag_group_id, name: g.name, group_code: g.group_code, is_target_of: false, edges: ["feeds"], group_type: g.group_type };
}

function ensureFeeds(p: Puzzle, board: BoardGroup[], groupId: number) {
  const existing = p.rounds.find((r) => r.id === groupId);
  if (existing) {
    if (!existing.edges.includes("feeds")) existing.edges = [...existing.edges, "feeds"];
    return;
  }
  const round = feedsRoundFor(board, groupId);
  if (round) p.rounds.push(round);
}

/** Server data with the pending operations applied on top. Pure: inputs are not mutated.
 *  Does not model the server's complete-puzzle tag drop. */
export function applyPending(puzzles: Puzzle[], board: BoardGroup[], ops: PendingOp[]): Puzzle[] {
  const out: Puzzle[] = structuredClone(puzzles);
  for (const op of ops) {
    const p = out.find((x) => x.id === op.puzzleId);
    if (!p) continue;
    const answer = (id: number): PuzzleAnswer | undefined => p.answers.find((a) => a.id === id);
    switch (op.kind) {
      case "place": {
        const a = answer(op.answerId);
        if (!a) break;
        if (op.mode === "only") a.placements = [op.groupId];
        else if (!a.placements.includes(op.groupId)) a.placements = [...a.placements, op.groupId];
        a.no_meta = false;
        p.no_meta = false;
        ensureFeeds(p, board, op.groupId);
        break;
      }
      case "clearAnswer": {
        const a = answer(op.answerId);
        if (!a) break;
        a.placements = [];
        a.no_meta = false;
        break;
      }
      case "feedsNothing": {
        if (op.answerId != null) {
          const a = answer(op.answerId);
          if (!a) break;
          a.no_meta = op.on;
          if (op.on) a.placements = [];
        } else {
          p.no_meta = op.on;
          for (const a of p.answers) {
            a.no_meta = op.on;
            if (op.on) a.placements = [];
          }
        }
        break;
      }
      case "retag": {
        if (op.mode === "remove") {
          p.rounds = p.rounds.filter((r) => r.id !== op.groupId);
        } else if (op.mode === "move") {
          p.rounds = p.rounds.filter((r) => r.group_code == null);
          ensureFeeds(p, board, op.groupId);
        } else {
          ensureFeeds(p, board, op.groupId);
        }
        break;
      }
    }
  }
  return out;
}

// ---- rows ----

export type RowFilter =
  | { kind: "unassigned" }
  | { kind: "all" }
  | { kind: "feedsNothing" }
  | { kind: "meta"; groupId: number };

export interface MatchRow {
  key: string;
  puzzleId: number;
  answerId: number | null;
  puzzleName: string;
  answer: string | null;
  length: number | null;
  state: "assigned" | "excluded" | "unassigned";
  metaIds: number[];
  solved: boolean;
}

function rowsFor(p: Puzzle): MatchRow[] {
  if (p.answers.length > 0) {
    return [...p.answers]
      .sort((a, b) => a.position - b.position)
      .map((a) => ({
        key: `a:${p.id}:${a.id}`,
        puzzleId: p.id,
        answerId: a.id,
        puzzleName: p.name,
        answer: a.answer,
        length: a.answer.replace(/\s/g, "").length,
        state: answerState(a),
        metaIds: [...a.placements],
        solved: p.solved,
      }));
  }
  if (p.expected_answers === 0) return [];
  const metaIds = metaFeedIds(p);
  const state = p.no_meta ? "excluded" : metaIds.length > 0 ? "assigned" : "unassigned";
  return [{
    key: `p:${p.id}`, puzzleId: p.id, answerId: null, puzzleName: p.name, answer: null, length: null,
    state, metaIds, solved: p.solved,
  }];
}

function allRows(puzzles: Puzzle[]): MatchRow[] {
  return puzzles.filter(isFeeder).flatMap(rowsFor);
}

function matchesFilter(r: MatchRow, f: RowFilter): boolean {
  switch (f.kind) {
    case "all": return true;
    case "unassigned": return r.state === "unassigned";
    case "feedsNothing": return r.state === "excluded";
    case "meta": return r.metaIds.includes(f.groupId) && (r.answerId !== null || !r.solved);
  }
}

export function buildRows(
  puzzles: Puzzle[],
  opts: { filter: RowFilter; find: string; sort: { col: "puzzle" | "answer" | "len"; dir: "asc" | "desc" } },
): { answers: MatchRow[]; unsolved: MatchRow[] } {
  const needle = opts.find.trim().toLowerCase();
  const rows = allRows(puzzles).filter(
    (r) =>
      matchesFilter(r, opts.filter) &&
      (!needle || r.puzzleName.toLowerCase().includes(needle) || (r.answer ?? "").toLowerCase().includes(needle)),
  );
  const sign = opts.sort.dir === "asc" ? 1 : -1;
  const cmp = (a: MatchRow, b: MatchRow): number => {
    if (opts.sort.col === "len") {
      if (a.length == null || b.length == null) return a.length == null ? (b.length == null ? 0 : 1) : -1;
      return (a.length - b.length) * sign;
    }
    if (opts.sort.col === "answer") {
      if (a.answer == null || b.answer == null) return a.answer == null ? (b.answer == null ? 0 : 1) : -1;
      return a.answer.localeCompare(b.answer) * sign;
    }
    return a.puzzleName.localeCompare(b.puzzleName) * sign;
  };
  rows.sort(cmp);
  return {
    answers: rows.filter((r) => !(r.answerId === null && !r.solved)),
    unsolved: rows.filter((r) => r.answerId === null && !r.solved),
  };
}

export type OpTarget =
  | { kind: "meta"; groupId: number; groupCode: string }
  | { kind: "feedsNothing" }
  | { kind: "unassign" };

/** What a tap does: the spec's table, row for row. */
export function opFor(row: MatchRow, target: OpTarget, puzzles: Puzzle[]): PendingOp[] {
  const { puzzleId, answerId } = row;
  if (answerId !== null) {
    if (target.kind === "meta") {
      return [{
        kind: "place", puzzleId, answerId, groupId: target.groupId, groupCode: target.groupCode,
        mode: row.state === "assigned" ? "only" : "add",
      }];
    }
    if (target.kind === "feedsNothing") return [{ kind: "feedsNothing", puzzleId, answerId, on: true }];
    const ops: PendingOp[] = [{ kind: "clearAnswer", puzzleId, answerId }];
    if (row.state === "excluded") ops.push({ kind: "feedsNothing", puzzleId, answerId, on: false });
    return ops;
  }
  if (target.kind === "meta") {
    return [{
      kind: "retag", puzzleId, groupId: target.groupId, groupCode: target.groupCode,
      mode: row.metaIds.length > 0 ? "move" : "add",
    }];
  }
  if (target.kind === "feedsNothing") return [{ kind: "feedsNothing", puzzleId, answerId: null, on: true }];
  if (row.state === "excluded") return [{ kind: "feedsNothing", puzzleId, answerId: null, on: false }];
  const p = puzzles.find((x) => x.id === puzzleId);
  return row.metaIds.flatMap((groupId): PendingOp[] => {
    const code = p?.rounds.find((r) => r.id === groupId)?.group_code;
    return code ? [{ kind: "retag", puzzleId, groupId, groupCode: code, mode: "remove" }] : [];
  });
}

/** The ops that undo a tap. `row` is the row as it was BEFORE the tap; `puzzles` is the
 *  data with the tap applied (a puzzle row's inverse reads the metas it now sits on).
 *  null = no Undo offered (previous state was not unassigned or a single meta). */
export function inverseOps(row: MatchRow, puzzles: Puzzle[], board: BoardGroup[]): PendingOp[] | null {
  const { puzzleId, answerId } = row;
  if (row.state === "unassigned") {
    if (answerId !== null) return [{ kind: "clearAnswer", puzzleId, answerId }];
    const p = puzzles.find((x) => x.id === puzzleId);
    const ops = (p?.rounds ?? [])
      .filter((r) => r.group_code != null && r.edges.includes("feeds"))
      .map((r): PendingOp => ({ kind: "retag", puzzleId, groupId: r.id, groupCode: r.group_code as string, mode: "remove" }));
    return ops.length > 0 ? ops : null;
  }
  if (row.state === "assigned" && row.metaIds.length === 1) {
    const groupId = row.metaIds[0];
    const groupCode = board.find((g) => g.tag_group_id === groupId)?.group_code;
    if (!groupCode) return null;
    if (answerId !== null) return [{ kind: "place", puzzleId, answerId, groupId, groupCode, mode: "only" }];
    return [{ kind: "retag", puzzleId, groupId, groupCode, mode: "move" }];
  }
  return null;
}

// ---- selection (the tap flow) ----

export type Selection = { kind: "none" } | { kind: "row"; key: string } | { kind: "fill"; groupId: number };

export type Tap =
  | { kind: "row"; row: MatchRow }
  | { kind: "target"; target: OpTarget }
  | { kind: "meta"; groupId: number; groupCode: string }
  | { kind: "escape" };

const NONE: Selection = { kind: "none" };

function groupCodeOf(puzzles: Puzzle[], groupId: number): string | null {
  for (const p of puzzles) {
    const code = p.rounds.find((r) => r.id === groupId)?.group_code;
    if (code) return code;
  }
  return null;
}

/** The tap flow: answer first (row, then target) or meta first (fill mode, each row
 *  tapped is placed). Pure; the caller enqueues `ops` and keeps `sel`. */
export function tapResult(sel: Selection, tap: Tap, puzzles: Puzzle[]): { sel: Selection; ops: PendingOp[] } {
  const stay = (s: Selection) => ({ sel: s, ops: [] as PendingOp[] });
  if (tap.kind === "escape") return stay(NONE);

  if (tap.kind === "row") {
    if (sel.kind === "fill") {
      const groupCode = groupCodeOf(puzzles, sel.groupId);
      if (!groupCode) return stay(sel);
      return { sel, ops: opFor(tap.row, { kind: "meta", groupId: sel.groupId, groupCode }, puzzles) };
    }
    if (sel.kind === "row" && sel.key === tap.row.key) return stay(NONE);
    return stay({ kind: "row", key: tap.row.key });
  }

  if (tap.kind === "meta") {
    if (sel.kind === "row") return tapResult(sel, { kind: "target", target: tap }, puzzles);
    if (sel.kind === "fill" && sel.groupId === tap.groupId) return stay(NONE);
    return stay({ kind: "fill", groupId: tap.groupId });
  }

  // target
  if (sel.kind !== "row") return stay(sel);
  const row = allRows(puzzles).find((r) => r.key === sel.key);
  if (!row) return stay(NONE);
  return { sel: NONE, ops: opFor(row, tap.target, puzzles) };
}

/** Drop a selection whose row or meta no longer exists (another user's change arrived). */
export function reconcileSelection(sel: Selection, rowKeys: Set<string>, metaIds: Set<number>): Selection {
  if (sel.kind === "row" && !rowKeys.has(sel.key)) return NONE;
  if (sel.kind === "fill" && !metaIds.has(sel.groupId)) return NONE;
  return sel;
}

/** Every row the panel could show, for selection lookups. */
export function allMatchRows(puzzles: Puzzle[]): MatchRow[] {
  return allRows(puzzles);
}
