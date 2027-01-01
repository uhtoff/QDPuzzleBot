import type { BoardGroup, GivenAnswer, MiniPuzzle, Puzzle, PuzzleAnswer, PuzzleTagGroup } from "../types";
import { compareNames } from "./nameSort";
import { answerState, isPlainGroup } from "./placements";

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
const feedsRound = (p: Puzzle, groupId: number) => p.rounds.some((r) => r.id === groupId && r.edges.includes("feeds"));
/** Feeds rounds that are metas: a group code and, when the board is known, a target
 *  (mirrors placements.eligible_targets, which needs target_of(gid) > 0). */
const metaFeedIds = (p: Puzzle, targeted?: ReadonlySet<number>) =>
  p.rounds
    .filter((r) => r.group_code != null && r.edges.includes("feeds") && (!targeted || targeted.has(r.id)))
    .map((r) => r.id);

const targetedIds = (board?: BoardGroup[]): ReadonlySet<number> | undefined =>
  board ? new Set(board.filter((g) => (g.target_puzzle_id ?? 0) > 0).map((g) => g.tag_group_id)) : undefined;

/** The plain groups the panel lists, in board order: no target puzzle, and a code to tag by.
 *  A puzzle in a plain group is not unassigned (user, 2026-12-27; bot/core/placements.py
 *  plain_group_ids). */
export const plainGroups = (board: BoardGroup[]): BoardGroup[] => board.filter((g) => isPlainGroup(g) && g.group_code != null);

/** How many puzzles are in a plain group. */
export const memberCount = (g: BoardGroup, puzzles: Puzzle[]): number =>
  puzzles.filter((p) => p.rounds.some((r) => r.id === g.tag_group_id)).length;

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

/** Feeds the group as a member: the group's own (self-feeding) target is not one. */
const feedsAsMember = (p: Puzzle, groupId: number) =>
  p.rounds.some((r) => r.id === groupId && !r.is_target_of && r.edges.includes("feeds"));

function isMetameta(g: BoardGroup, puzzles: Puzzle[]): boolean {
  const members = puzzles.filter((p) => feedsAsMember(p, g.tag_group_id));
  return members.length > 0 && members.every(isTarget);
}

export type MetaKind = "meta" | "metameta" | "capstone" | "runaround";

/** What the board calls this group's target — mirrors bot/core/matching.py
 *  classify_meta, the one Python rule (board badge, Metas table, !feeders,
 *  Discord glyphs): Runaround by stored type; then from the members other than
 *  the group's own target: every feeds member a target → metameta; any feeds
 *  member → meta; only informs members → capstone; no members → the stored
 *  type (Capstone → capstone, else meta). null for a group with no target. */
export function metaKind(g: BoardGroup, puzzles: Puzzle[]): MetaKind | null {
  if (g.bucket != null || g.tag_group_id <= 0 || (g.target_puzzle_id ?? 0) <= 0) return null;
  if (g.group_type === "Runaround") return "runaround";
  if (isMetameta(g, puzzles)) return "metameta";
  if (puzzles.some((p) => feedsAsMember(p, g.tag_group_id))) return "meta";
  const informs = puzzles.some((p) =>
    p.rounds.some((r) => r.id === g.tag_group_id && !r.is_target_of && r.edges.includes("informs")));
  if (informs) return "capstone";
  return g.group_type === "Capstone" ? "capstone" : "meta";
}

/** The groups that take an expected count and get matched, in board order: any group whose
 *  target is fed through feeds tags, whoever feeds it, so "meta" and "metameta" alike (user,
 *  2026-12-11). Mirrors bot/core/matching.py takes_feeding_answers. */
export function listedMetas(board: BoardGroup[], puzzles: Puzzle[]): BoardGroup[] {
  return board.filter((g) => {
    const kind = metaKind(g, puzzles);
    return kind === "meta" || kind === "metameta";
  });
}

const ownCount = (p: Puzzle) => p.expected_answers || 1;
const minisOf = (g: BoardGroup, puzzles: Puzzle[]) =>
  puzzles.find((p) => p.id === g.target_puzzle_id)?.mini_puzzles ?? [];

/** The answers the minis of the group's target puzzle are expected to give (a zero count
 *  reads as 1). Mirrors matching.mini_total. */
export function miniTotal(g: BoardGroup, puzzles: Puzzle[]): number {
  return minisOf(g, puzzles).reduce((n, m) => n + ownCount(m), 0);
}

/** The group's Expect. A hand-set value wins. Unset: a group with no minis stays unknown;
 *  with minis it is the minis' total plus every feeder's own count, a guess when any
 *  counted puzzle's own count is. Mirrors matching.effective_expected. */
export function effectiveExpected(g: BoardGroup, puzzles: Puzzle[]): { expected: number | null; confirmed: boolean } {
  if (g.expected_feeding_answers != null) {
    return { expected: g.expected_feeding_answers, confirmed: g.expected_feeding_answers_confirmed ?? true };
  }
  const minis = minisOf(g, puzzles);
  if (minis.length === 0) return { expected: null, confirmed: true };
  const counted = [...minis, ...puzzles.filter((p) => feedsRound(p, g.tag_group_id))];
  return {
    expected: counted.reduce((n, p) => n + ownCount(p), 0),
    confirmed: counted.every((p) => p.expected_answers_confirmed),
  };
}

/** The count for one mini: the given answers placed on it (mirrors given_count in
 *  bot/core/matching.py). No expected count set is unconstrained. */
export function givenCount(mini: MiniPuzzle, givenAnswers: GivenAnswer[]): MetaCount {
  const assigned = givenAnswers.filter((a) => (a.placed_on ?? []).includes(mini.id)).length;
  const expected = mini.given_expected ?? null;
  return {
    groupId: mini.id, assigned, pending: 0, expected,
    confirmed: expected === null ? true : (mini.given_expected_confirmed ?? true),
    need: expected === null ? null : expected - assigned,
  };
}

export function groupCount(g: BoardGroup, puzzles: Puzzle[]): MetaCount {
  let assigned = 0;
  let pending = 0;
  // Every puzzle on the board counts, a target puzzle included (user, 2026-12-10).
  for (const p of puzzles) {
    const placedHere = p.answers.filter((a) => a.placements.includes(g.tag_group_id)).length;
    assigned += placedHere;
    if (feedsRound(p, g.tag_group_id) && !p.solved && placedHere === 0) pending += 1;
  }
  // The target puzzle's minis are not board rows: they sit in its mini_puzzles. A mini has no
  // placements, every answer it has belongs to this group, and what it still owes is on its
  // way (user, 2026-12-13).
  for (const m of minisOf(g, puzzles)) {
    assigned += m.answers.length;
    if (!m.solved) pending += Math.max(ownCount(m) - m.answers.length, 0);
  }
  const { expected, confirmed } = effectiveExpected(g, puzzles);
  return {
    groupId: g.tag_group_id,
    assigned,
    pending,
    expected,
    confirmed,
    need: expected == null ? null : expected - assigned - pending,
  };
}

/** What the Expect editor may not go below: the answers the minis give. */
export const expectMinimum = miniTotal;

/** "6", "6?" or empty (unknown; the worked-out number returns). Refuses junk and a number
 *  below the minimum, with the server's sentence (below_minis). */
export function checkExpectedInput(
  g: BoardGroup, puzzles: Puzzle[], text: string,
): { ok: true; count: number | null; guess: boolean } | { ok: false; message: string } {
  const t = text.trim();
  if (!t) return { ok: true, count: null, guess: false };
  if (!/^\d+\??$/.test(t)) {
    return { ok: false, message: "Enter a number, a number followed by ? for a guess, or leave empty." };
  }
  const count = parseInt(t, 10);
  const min = expectMinimum(g, puzzles);
  if (count < min) return { ok: false, message: `It can't be set below the ${min} answers its minis give.` };
  return { ok: true, count, guess: t.endsWith("?") };
}

/** The mini badge: solved members over every member tagged onto the parent as a target, its
 *  minis plus (when it is a visible group's target) that group's feeders. `feeders` is how many
 *  of the total are feeders. */
export function memberBadge(
  parent: Puzzle, group: BoardGroup | null, puzzles: Puzzle[],
): { solved: number; total: number; feeders: number } {
  const members: Puzzle[] = [...parent.mini_puzzles];
  // Deliberately leaves the parent itself out, while effectiveExpected counts a self-feeding target.
  const feeders = group ? puzzles.filter((p) => p.id !== parent.id && feedsRound(p, group.tag_group_id)) : [];
  members.push(...feeders);
  return { solved: members.filter((m) => m.solved).length, total: members.length, feeders: feeders.length };
}

/** The badge numbers per puzzle id, only for puzzles that have minis. HuntBoard computes this
 *  once for every view that shows a badge (not once per column), so each row is handed three plain numbers and its props hold still unless its own
 *  numbers change. */
export type MiniBadges = Map<number, { solved: number; total: number; feeders: number }>;

export function miniBadges(board: BoardGroup[]): MiniBadges {
  const puzzles = panelPuzzles(board);
  const out: MiniBadges = new Map();
  for (const p of puzzles) {
    if (p.mini_puzzles.length === 0) continue;
    const group = board.find((g) => g.bucket == null && g.target_puzzle_id === p.id) ?? null;
    out.set(p.id, memberBadge(p, group, puzzles));
  }
  return out;
}

/** What leaving the Expect editor does: an unchanged value never saves (it would turn a
 *  worked-out number into a hand-set one); clearing saves only when something is stored. */
export function expectEditAction(g: BoardGroup, puzzles: Puzzle[], text: string): "save" | "none" {
  const c = groupCount(g, puzzles);
  const t = text.trim();
  if (t === (c.expected == null ? "" : formatExpected(c))) return "none";
  if (t === "" && g.expected_feeding_answers == null) return "none";
  return "save";
}

/** `scope`: count only the rows the panel's Show control shows (absent: every row). */
export function huntTotals(board: BoardGroup[], puzzles: Puzzle[], scope?: RowScope): { stillNeeded: number; unassigned: number } {
  let stillNeeded = 0;
  for (const g of listedMetas(board, puzzles)) {
    const need = groupCount(g, puzzles).need;
    if (need != null && need > 0) stillNeeded += need;
  }
  const unassigned = allRows(puzzles, board).filter((r) => r.state === "unassigned" && inScope(r, scope)).length;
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

/** The count in a group's header (By group and Arrange). With an Expect: the answers in
 *  against it, as the Matching panel counts them (user, 2026-12-31). Without one, or on a
 *  group that takes none: the solved feeders of those tagged. The group's own puzzles are
 *  enough: an answer placed here belongs to a puzzle tagged here. */
export function headerProgress(g: BoardGroup): { count: string; noun: "answers" | "feeders solved" } {
  if (listedMetas([g], g.puzzles).length > 0) {
    const c = groupCount(g, g.puzzles);
    if (c.expected != null) return { count: `${c.assigned}/${formatExpected(c)}`, noun: "answers" };
  }
  return { count: `${g.num_solved_feeders}/${g.num_feeders}`, noun: "feeders solved" };
}

export function formatNeed(c: MetaCount): string {
  if (c.need == null) return "";
  const text = c.need < 0 ? `${-c.need} over` : String(c.need);
  return c.confirmed ? text : `${text}?`;
}

// ---- pending operations ----

export type PendingOp =
  | { kind: "place"; puzzleId: number; answerId: number; groupId: number; groupCode: string; mode: "add" | "only" | "remove" }
  | { kind: "clearAnswer"; puzzleId: number; answerId: number }
  | { kind: "feedsNothing"; puzzleId: number; answerId: number | null; on: boolean }
  /** `plain`: the group has no target, so this is membership only (a "none" edge). */
  | { kind: "retag"; puzzleId: number; groupId: number; groupCode: string; mode: "add" | "move" | "remove"; plain?: boolean };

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

/** Membership of a plain group. In: tag_with_edge(..., "none"). A move sweeps the "none" edges
 *  of other groups first (tag_edge_only). Out: the whole tag goes. Placements are untouched. */
function joinPlain(p: Puzzle, board: BoardGroup[], groupId: number, mode: "add" | "move" | "remove") {
  if (mode !== "add") {
    p.rounds = p.rounds
      .map((r) => (mode === "move" && r.id !== groupId ? { ...r, edges: r.edges.filter((e) => e !== "none") } : r))
      .filter((r) => (mode === "remove" ? r.id !== groupId : r.edges.length > 0));
  }
  if (mode === "remove") return;
  const existing = p.rounds.find((r) => r.id === groupId);
  if (existing) existing.edges = ["none"];
  else {
    const round = feedsRoundFor(board, groupId);
    if (round) p.rounds.push({ ...round, edges: ["none"] });
  }
}

const hasTarget = (board: BoardGroup[], groupId: number) =>
  (board.find((b) => b.tag_group_id === groupId)?.target_puzzle_id ?? 0) > 0;

/** placements.unplace_all: take every answer off a group. */
function unplaceAll(p: Puzzle, groupId: number) {
  for (const a of p.answers) a.placements = a.placements.filter((g) => g !== groupId);
}

/** untag_from(edge="feeds") on every feeds round except `keep` (tag_edge_only's sweep, and the
 *  puzzle form of set_feeds_nothing), or on round `only`: unplace_all, drop the feeds edge, and
 *  the round once it has no edge left. */
function dropFeeds(p: Puzzle, keep?: number, only?: number) {
  const dropped = p.rounds.filter(
    (r) => r.id !== keep && (only === undefined || r.id === only) && r.edges.includes("feeds"));
  for (const r of dropped) unplaceAll(p, r.id);
  p.rounds = p.rounds
    .map((r) => (dropped.includes(r) ? { ...r, edges: r.edges.filter((e) => e !== "feeds") } : r))
    .filter((r) => r.edges.length > 0);
}

/** tag_with_edge(..., "feeds") for a group with a target: placements.place_on_join.
 *  `every` (a whole-puzzle move, tag_edge_only): every answer joins and every flag clears.
 *  A single-answer puzzle: place_all(only=False) and set_puzzle_feeds_nothing(False).
 *  A multi-answer one: a puzzle-level feeds_nothing is cleared (every answer's too),
 *  then only answers neither on another group nor flagged feeds_nothing join.
 *  Board placements are already effective, so any other group counts. */
function placeAll(p: Puzzle, board: BoardGroup[], groupId: number, every = false) {
  if (!hasTarget(board, groupId)) return;
  const multi = !every && Math.max(p.answers.length, p.expected_answers) >= 2;
  if (!multi || p.feeds_nothing) {
    p.feeds_nothing = false;
    for (const a of p.answers) a.feeds_nothing = false;
  }
  for (const a of p.answers) {
    if (a.placements.includes(groupId)) continue;
    if (multi && (a.feeds_nothing || a.placements.length > 0)) continue;
    a.placements = [...a.placements, groupId];
  }
}

/** Server data with the pending operations applied on top. Pure: inputs are not mutated.
 *  Each op mirrors what the server's path does (puzzle_service / placements.py).
 *  Does not model the server's complete-puzzle tag drop (_untag_unused_feeds). */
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
        if (op.mode === "remove") {
          // unplace_answer: the answer leaves that meta, and the puzzle too once none of its
          // answers is there (_untag_emptied; a meta keeps its own group, server-side).
          a.placements = a.placements.filter((g) => g !== op.groupId);
          if (!p.is_meta && !p.answers.some((x) => x.placements.includes(op.groupId))) dropFeeds(p, undefined, op.groupId);
          break;
        }
        const left = op.mode === "only" ? a.placements.filter((g) => g !== op.groupId) : [];
        if (op.mode === "only") a.placements = [op.groupId];
        else if (!a.placements.includes(op.groupId)) a.placements = [...a.placements, op.groupId];
        a.feeds_nothing = false;
        p.feeds_nothing = false;
        ensureFeeds(p, board, op.groupId);
        // _untag_emptied: a move leaves no trace, so a meta the answer left holding none of the
        // puzzle's answers loses the puzzle (a metapuzzle's last tag stays, server-side).
        for (const g of left) {
          if (!p.is_meta && !p.answers.some((x) => x.placements.includes(g))) dropFeeds(p, undefined, g);
        }
        break;
      }
      case "clearAnswer": {
        const a = answer(op.answerId);
        if (!a) break;
        a.placements = [];
        a.feeds_nothing = false;
        break;
      }
      case "feedsNothing": {
        if (op.answerId != null) {
          const a = answer(op.answerId);
          if (!a) break;
          a.feeds_nothing = op.on;
          if (op.on) a.placements = [];
        } else {
          // set_feeds_nothing, puzzle form: on drops every feeds tag first.
          if (op.on) dropFeeds(p);
          p.feeds_nothing = op.on;
          for (const a of p.answers) {
            a.feeds_nothing = op.on;
            if (op.on) a.placements = [];
          }
        }
        break;
      }
      case "retag": {
        if (op.plain) {
          joinPlain(p, board, op.groupId, op.mode);
          break;
        }
        if (op.mode === "remove") {
          // untag_from(edge="feeds") -- the panel only ever removes feeds (retagParams):
          // unplace_all and drop that edge; an informs edge (and so the tag) stays.
          // No feeds edge there: a no-op, as the server's guard makes it.
          dropFeeds(p, undefined, op.groupId);
        } else {
          // move = tag_edge_only (sweep the other feeds groups, then tag); add = tag_with_edge.
          if (op.mode === "move") dropFeeds(p, op.groupId);
          ensureFeeds(p, board, op.groupId);
          placeAll(p, board, op.groupId, op.mode === "move");
        }
        break;
      }
    }
  }
  return out;
}

/** The retag request a panel op sends. On a meta the panel deals only in feeds: an add tags
 *  with feeds and a remove takes ONLY the feeds edge (without one the server deletes the whole
 *  tag, informs included). A move keeps the group's default edge (tag_edge_only). On a plain
 *  group an add tags with "none" and a remove takes the whole tag. */
export function retagParams(op: Extract<PendingOp, { kind: "retag" }>): {
  puzzleId: number; metaCode: string; mode: "add" | "move" | "remove"; edge?: "feeds" | "none";
} {
  if (op.plain) {
    return { puzzleId: op.puzzleId, metaCode: op.groupCode, mode: op.mode, ...(op.mode === "add" ? { edge: "none" as const } : {}) };
  }
  return {
    puzzleId: op.puzzleId, metaCode: op.groupCode, mode: op.mode,
    ...(op.mode === "move" ? {} : { edge: "feeds" as const }),
  };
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
  /** "assigned": on a meta, or (feeding none) in a plain group. */
  state: "assigned" | "excluded" | "unassigned";
  metaIds: number[];
  /** The plain groups its puzzle is in. */
  groupIds: number[];
  solved: boolean;
  /** A target puzzle's row. It is listed and counted by the same rules as any puzzle's
   *  (user, 2026-12-11); the flag only drives the Show control and the row's tag. */
  isMeta: boolean;
  /** The name of the group this puzzle is the target of, or null. */
  targetOf: string | null;
}

/** The Show control: every row, a target puzzle's rows only, or the others only. */
export type RowScope = "all" | "targets" | "others";

/** What Show starts on, and what the Matching button counts (user, 2026-12-27). */
export const DEFAULT_SCOPE: RowScope = "others";

/** The scope a filter's list uses. Show narrows Unassigned and All only: a meta's Assigned count
 *  and the Feeds nothing count open a list of every row they counted, metas' answers included. */
export const scopeFor = (filter: RowFilter, scope: RowScope): RowScope =>
  filter.kind === "unassigned" || filter.kind === "all" ? scope : "all";

const inScope = (r: MatchRow, scope?: RowScope): boolean =>
  scope === undefined || scope === "all" || (scope === "targets") === r.isMeta;

interface RowGroups { targeted?: ReadonlySet<number>; plain: ReadonlySet<number> }

function rowsFor(p: Puzzle, { targeted, plain }: RowGroups): MatchRow[] {
  const groupIds = p.rounds.filter((r) => plain.has(r.id)).map((r) => r.id);
  const grouped = (state: MatchRow["state"]) => (state === "unassigned" && groupIds.length > 0 ? "assigned" : state);
  const isMeta = isTarget(p);
  const targetOf = p.rounds.find((r) => r.is_target_of)?.name ?? null;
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
        state: grouped(answerState(a)),
        metaIds: [...a.placements],
        groupIds,
        solved: p.solved,
        isMeta,
        targetOf,
      }));
  }
  if (p.expected_answers === 0) return [];
  const metaIds = metaFeedIds(p, targeted);
  const state = p.feeds_nothing ? "excluded" : metaIds.length > 0 ? "assigned" : "unassigned";
  return [{
    key: `p:${p.id}`, puzzleId: p.id, answerId: null, puzzleName: p.name, answer: null, length: null,
    state: grouped(state), metaIds, groupIds, solved: p.solved, isMeta, targetOf,
  }];
}

function allRows(puzzles: Puzzle[], board?: BoardGroup[]): MatchRow[] {
  const groups = { targeted: targetedIds(board), plain: new Set((board ?? []).filter(isPlainGroup).map((g) => g.tag_group_id)) };
  return puzzles.flatMap((p) => rowsFor(p, groups));
}

function matchesFilter(r: MatchRow, f: RowFilter): boolean {
  switch (f.kind) {
    case "all": return true;
    case "unassigned": return r.state === "unassigned";
    case "feedsNothing": return r.state === "excluded";
    case "meta": return isOnMeta(r, f.groupId) && (r.answerId !== null || !r.solved);
  }
}

/** `rows` with the pinned ones first, each part keeping its order. */
export function pinFirst<T, K>(rows: T[], keyOf: (row: T) => K, pinned?: ReadonlySet<K>): T[] {
  if (!pinned || pinned.size === 0) return rows;
  return [...rows.filter((r) => pinned.has(keyOf(r))), ...rows.filter((r) => !pinned.has(keyOf(r)))];
}

export function buildRows(
  puzzles: Puzzle[],
  opts: {
    filter: RowFilter; find: string; sort: { col: "puzzle" | "answer" | "len"; dir: "asc" | "desc" };
    /** When given, a feeds tag to a group with no target does not count as a meta. */
    board?: BoardGroup[];
    /** The Show control; absent means every row. */
    scope?: RowScope;
    /** Keys of the rows to list first (those on the selected meta), sorted among themselves. */
    pinned?: ReadonlySet<string>;
  },
): { answers: MatchRow[]; unsolved: MatchRow[] } {
  const needle = opts.find.trim().toLowerCase();
  const rows = allRows(puzzles, opts.board).filter(
    (r) =>
      matchesFilter(r, opts.filter) &&
      inScope(r, opts.scope) &&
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
    return compareNames(a.puzzleName, b.puzzleName) * sign;
  };
  const sorted = pinFirst(rows.sort(cmp), (r) => r.key, opts.pinned);
  return {
    answers: sorted.filter((r) => !(r.answerId === null && !r.solved)),
    unsolved: sorted.filter((r) => r.answerId === null && !r.solved),
  };
}

export type OpTarget =
  | { kind: "meta"; groupId: number; groupCode: string }
  | { kind: "group"; groupId: number; groupCode: string }
  | { kind: "feedsNothing" }
  | { kind: "unassign" };

/** What a tap does: the spec's table, row for row. */
export function opFor(row: MatchRow, target: OpTarget, puzzles: Puzzle[]): PendingOp[] {
  const { puzzleId, answerId } = row;
  if (target.kind === "group") {
    // The whole puzzle, whichever of its answers was tapped; metas keep what they have.
    if (row.groupIds.includes(target.groupId)) return [];
    return [{
      kind: "retag", puzzleId, groupId: target.groupId, groupCode: target.groupCode,
      mode: row.groupIds.length > 0 ? "move" : "add", plain: true,
    }];
  }
  // Already effectively there (answer placed / unsolved puzzle tagged feeds): nothing to do.
  if (target.kind === "meta" && row.metaIds.includes(target.groupId)) return [];
  if (answerId !== null) {
    if (target.kind === "meta") {
      return [{
        kind: "place", puzzleId, answerId, groupId: target.groupId, groupCode: target.groupCode,
        mode: row.metaIds.length > 0 ? "only" : "add",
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

/** "Also feeds…" adds a second meta, so it is offered only once a row is on one: before
 *  that it would do just what tapping a meta does (user, 2026-12-15). */
export const canAlsoFeed = (row: MatchRow): boolean => row.metaIds.length > 0;

/** The hint once a row is selected: a tap moves a row already on a meta, and puts any
 *  other row on one. */
export function selectionHint(row: MatchRow, label: string): string {
  return row.metaIds.length > 0
    ? `Now tap a meta to move ${label} there`
    : `Now tap a meta to put ${label} on it`;
}

/** Is `row` already on meta (or in plain group) `groupId`? A tap there removes it (shown red,
 *  asked first). */
export const isOnMeta = (row: MatchRow, groupId: number): boolean =>
  row.metaIds.includes(groupId) || row.groupIds.includes(groupId);

/** "Back to unassigned" takes meta placements and "feeds nothing" away, so a row that is only
 *  in a plain group has nothing for it to do. */
export const canUnassign = (row: MatchRow): boolean => row.metaIds.length > 0 || row.state === "excluded";

/** The ops that take `row` off meta `groupId` (user, 2026-12-09): an answer is unplaced from
 *  it (unplace_answer), an unsolved puzzle loses its feeds tag there (untag_from, feeds). */
export function removeOps(row: MatchRow, groupId: number, groupCode: string): PendingOp[] {
  if (!isOnMeta(row, groupId)) return [];
  if (row.groupIds.includes(groupId)) {
    return [{ kind: "retag", puzzleId: row.puzzleId, groupId, groupCode, mode: "remove", plain: true }];
  }
  return row.answerId !== null
    ? [{ kind: "place", puzzleId: row.puzzleId, answerId: row.answerId, groupId, groupCode, mode: "remove" }]
    : [{ kind: "retag", puzzleId: row.puzzleId, groupId, groupCode, mode: "remove" }];
}

/** The ops that undo a tap. `row` is the row as it was BEFORE the tap; `before` is the data
 *  before the tap and `after` the data with the tap applied (a puzzle row's inverse reads the
 *  metas it now sits on; a newly placed answer's inverse also removes the feeds tag the place
 *  added, which `before` shows was not there).
 *  null = no Undo offered (previous state was not unassigned or a single meta). */
export function inverseOps(row: MatchRow, before: Puzzle[], after: Puzzle[], board: BoardGroup[]): PendingOp[] | null {
  const { puzzleId, answerId } = row;
  if (row.metaIds.length === 0 && row.state !== "excluded") {
    if (answerId !== null) {
      const ops: PendingOp[] = [{ kind: "clearAnswer", puzzleId, answerId }];
      const pb = before.find((x) => x.id === puzzleId);
      const placedBefore = pb?.answers.find((a) => a.id === answerId)?.placements ?? [];
      const placedNow = after.find((x) => x.id === puzzleId)?.answers.find((a) => a.id === answerId)?.placements ?? [];
      for (const groupId of placedNow.filter((g) => !placedBefore.includes(g))) {
        const hadFeeds = pb?.rounds.some((r) => r.id === groupId && r.edges.includes("feeds"));
        const groupCode = board.find((g) => g.tag_group_id === groupId)?.group_code;
        if (!hadFeeds && groupCode) ops.push({ kind: "retag", puzzleId, groupId, groupCode, mode: "remove" });
      }
      return ops;
    }
    // Only the feeds tags the tap added (before vs after), as the answer branch does: a
    // feeds tag to a targetless group left the row unassigned and was there all along.
    const p = after.find((x) => x.id === puzzleId);
    const pb = before.find((x) => x.id === puzzleId);
    const ops = (p?.rounds ?? [])
      .filter((r) => r.group_code != null && r.edges.includes("feeds") && !(pb && feedsRound(pb, r.id)))
      .map((r): PendingOp => ({ kind: "retag", puzzleId, groupId: r.id, groupCode: r.group_code as string, mode: "remove" }));
    return ops.length > 0 ? ops : null;
  }
  if (row.metaIds.length === 1) {
    const groupId = row.metaIds[0];
    const groupCode = board.find((g) => g.tag_group_id === groupId)?.group_code;
    if (!groupCode) return null;
    if (answerId !== null) return [{ kind: "place", puzzleId, answerId, groupId, groupCode, mode: "only" }];
    return [{ kind: "retag", puzzleId, groupId, groupCode, mode: "move" }];
  }
  return null;
}

/** The ops that undo putting `row`'s puzzle in plain group `groupId`: out again, or back to the
 *  one group it was in. null = no Undo (it was in several). */
export function inverseGroupOps(row: MatchRow, groupId: number, groupCode: string, board: BoardGroup[]): PendingOp[] | null {
  const op = (id: number, code: string, mode: "move" | "remove"): PendingOp[] =>
    [{ kind: "retag", puzzleId: row.puzzleId, groupId: id, groupCode: code, mode, plain: true }];
  if (row.groupIds.length === 0) return op(groupId, groupCode, "remove");
  if (row.groupIds.length > 1) return null;
  const code = board.find((g) => g.tag_group_id === row.groupIds[0])?.group_code;
  return code ? op(row.groupIds[0], code, "move") : null;
}

// ---- selection (the tap flow) ----

export type Selection = { kind: "none" } | { kind: "row"; key: string } | { kind: "fill"; groupId: number };

export type Tap =
  | { kind: "row"; row: MatchRow }
  | { kind: "target"; target: OpTarget }
  | { kind: "meta" | "group"; groupId: number; groupCode: string }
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
export function tapResult(
  sel: Selection, tap: Tap, puzzles: Puzzle[], board?: BoardGroup[],
): { sel: Selection; ops: PendingOp[] } {
  const stay = (s: Selection) => ({ sel: s, ops: [] as PendingOp[] });
  if (tap.kind === "escape") return stay(NONE);

  if (tap.kind === "row") {
    if (sel.kind === "fill") {
      // A plain group may be empty, so its code is read from the board, not from a member.
      const plain = plainGroups(board ?? []).find((g) => g.tag_group_id === sel.groupId);
      const groupCode = plain ? plain.group_code : groupCodeOf(puzzles, sel.groupId);
      if (!groupCode) return stay(sel);
      return { sel, ops: opFor(tap.row, { kind: plain ? "group" : "meta", groupId: sel.groupId, groupCode }, puzzles) };
    }
    if (sel.kind === "row" && sel.key === tap.row.key) return stay(NONE);
    return stay({ kind: "row", key: tap.row.key });
  }

  if (tap.kind !== "target") {  // a meta or a plain group
    if (sel.kind === "row") return tapResult(sel, { kind: "target", target: tap }, puzzles, board);
    if (sel.kind === "fill" && sel.groupId === tap.groupId) return stay(NONE);
    return stay({ kind: "fill", groupId: tap.groupId });
  }

  // target
  if (sel.kind !== "row") return stay(sel);
  const row = allRows(puzzles, board).find((r) => r.key === sel.key);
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
export function allMatchRows(puzzles: Puzzle[], board?: BoardGroup[]): MatchRow[] {
  return allRows(puzzles, board);
}
