import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle, PuzzleAnswer, PuzzleTagGroup } from "../types";
import {
  applyPending, buildRows, formatExpected, formatNeed, groupCount, huntTotals, inverseOps,
  isOverfill, listedMetas, opFor, panelPuzzles,
  type MatchRow, type MetaCount, type PendingOp,
} from "./matching";

// ---- the spec's shared fixture (stage 4 design, "Worked examples") ----
const FIRE = 1, WATER = 2, SKY = 3, EARTH = 4, SUN = 5;
const NAMES: Record<number, string> = { 1: "Fire", 2: "Water", 3: "Sky", 4: "Earth", 5: "Sun" };

const ans = (id: number, answer: string, placements: number[] = [], no_meta = false): PuzzleAnswer => ({
  id, answer, position: id, no_meta, placements,
});
const rd = (id: number, edges: string[], is_target_of = false): PuzzleTagGroup => ({
  id, name: NAMES[id], group_code: NAMES[id].toLowerCase(), is_target_of, edges, group_type: "Metapuzzle",
});
const mk = (id: number, name: string, o: Partial<Puzzle> = {}): Puzzle => ({
  id, name, url: null, channel_id: null, discord_url: null, discord_deep_url: null, sheet_url: null,
  is_meta: false, meta_kind: null, is_minimeta: false, no_meta: false, status: null, solved: false,
  on_solved_sheet: false, solution: null, answers: [], expected_answers: 1, expected_answers_confirmed: true,
  priority: null, puzzle_type: null, notes: [], start_time: null, solve_time: null, last_activity: null,
  activity: null, rounds: [], sheets: [], mini_puzzles: [], voice_channel_id: null, voice_url: null,
  voice_count: 0, ...o,
});

function fixturePuzzles(): Puzzle[] {
  return [
    mk(1, "P1", { solved: true, answers: [ans(1, "KIWI", [FIRE])], rounds: [rd(FIRE, ["feeds"])] }),
    mk(2, "P2", { rounds: [rd(FIRE, ["feeds"])] }),
    mk(3, "P3", { expected_answers: 2, answers: [ans(2, "FIG", [FIRE])], rounds: [rd(FIRE, ["feeds"])] }),
    mk(4, "P4", {
      solved: true, expected_answers: 2, answers: [ans(3, "LEMON", [FIRE]), ans(4, "LIME")],
      rounds: [rd(FIRE, ["feeds"]), rd(WATER, ["feeds"])],
    }),
    mk(5, "P5", {
      expected_answers: 2, answers: [ans(5, "PEAR", [WATER])], rounds: [rd(WATER, ["feeds"]), rd(SKY, ["feeds"])],
    }),
    mk(6, "P6"),
    mk(7, "P7", { solved: true, answers: [ans(6, "PLUM")] }),
    mk(8, "P8", { solved: true, answers: [ans(7, "DATE", [], true)] }),
    mk(9, "P9", { no_meta: true }),
    mk(10, "P10", { solved: true, expected_answers: 0, rounds: [rd(EARTH, ["feeds"])] }),
    mk(11, "P11", { solved: true, answers: [ans(8, "GRAPE", [EARTH])], rounds: [rd(EARTH, ["feeds"])] }),
    mk(12, "P12", { solved: true, answers: [ans(9, "OLIVE", [EARTH])], rounds: [rd(EARTH, ["feeds"])] }),
    mk(13, "P13", { solved: true, answers: [ans(10, "MELON", [EARTH])], rounds: [rd(EARTH, ["feeds"])] }),
    mk(14, "P14", { solved: true, answers: [ans(11, "PEACH", [])] }), // stored FIRE placement not effective
    mk(100, "M1", {
      is_meta: true, solved: true, answers: [ans(12, "EMBER", [SUN])],
      rounds: [rd(FIRE, ["target"], true), rd(SUN, ["feeds"])],
    }),
  ];
}

function fixtureBoard(puzzles: Puzzle[] = fixturePuzzles()): BoardGroup[] {
  const grp = (id: number, expected: number | null, confirmed: boolean, target: number): BoardGroup => ({
    tag_group_id: id, name: NAMES[id] ?? "", group_code: (NAMES[id] ?? "").toLowerCase(), bucket: null,
    puzzles: puzzles.filter((p) => p.rounds.some((r) => r.id === id)),
    target_solution: null, target_solved: false, num_feeders: 0, num_solved_feeders: 0,
    rollup_stale: false, rollup_error: null, source_mode: "round", group_type: "Metapuzzle",
    target_puzzle_id: target, expected_feeding_answers: expected, expected_feeding_answers_confirmed: confirmed,
  });
  const bucket = (id: number, b: "unassigned" | "feeds_nothing", ids: number[]): BoardGroup => ({
    ...grp(id, null, true, 0), name: b, group_code: null, bucket: b, group_type: null, target_puzzle_id: null,
    puzzles: puzzles.filter((p) => ids.includes(p.id)),
  });
  return [
    grp(FIRE, 5, true, 100), grp(WATER, 6, false, 102), grp(SKY, null, false, 103),
    grp(EARTH, 2, true, 104), grp(SUN, 3, true, 105),
    bucket(0, "unassigned", [6, 7, 14]), bucket(-1, "feeds_nothing", [8, 9]),
  ];
}

const setup = () => {
  const board = fixtureBoard();
  return { board, puzzles: panelPuzzles(board) };
};
const countOf = (id: number, board = fixtureBoard()) =>
  groupCount(board.find((g) => g.tag_group_id === id)!, panelPuzzles(board));
const placeAdd = (puzzleId: number, answerId: number, groupId: number): Extract<PendingOp, { kind: "place" }> => ({
  kind: "place", puzzleId, answerId, groupId, groupCode: NAMES[groupId].toLowerCase(), mode: "add",
});
function rowOf(puzzles: Puzzle[], key: string): MatchRow {
  const r = buildRows(puzzles, { filter: { kind: "all" }, find: "", sort: { col: "puzzle", dir: "asc" } });
  return [...r.answers, ...r.unsolved].find((x) => x.key === key)!;
}
const keys = (rows: MatchRow[]) => rows.map((r) => r.key);

describe("panelPuzzles / listedMetas", () => {
  it("lists each puzzle once across groups and buckets", () => {
    const { puzzles } = setup();
    expect(puzzles.map((p) => p.id).sort((a, b) => a - b)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 100]);
  });
  it("excludes the metameta SUN", () => {
    const { board, puzzles } = setup();
    expect(listedMetas(board, puzzles).map((g) => g.name)).toEqual(["Fire", "Water", "Sky", "Earth"]);
  });
});

describe("groupCount", () => {
  it("FIRE: 3 assigned, 1 pending, need 1", () => {
    expect(countOf(FIRE)).toMatchObject({ assigned: 3, pending: 1, expected: 5, confirmed: true, need: 1 });
  });
  it("WATER: P4 solved so not pending; guess", () => {
    expect(countOf(WATER)).toMatchObject({ assigned: 1, pending: 0, expected: 6, confirmed: false, need: 5 });
  });
  it("SKY: unknown expected", () => {
    expect(countOf(SKY)).toMatchObject({ assigned: 0, pending: 1, expected: null, need: null });
  });
  it("EARTH: over by one; P10 complete", () => {
    expect(countOf(EARTH)).toMatchObject({ assigned: 3, pending: 0, expected: 2, confirmed: true, need: -1 });
  });
  it("hunt totals", () => {
    const { board, puzzles } = setup();
    expect(huntTotals(board, puzzles)).toEqual({ stillNeeded: 6, unassigned: 4 });
  });
});

describe("isOverfill (spec table)", () => {
  const check = (gid: number, ops: PendingOp[], mutate?: (p: Puzzle[]) => void) => {
    const board = fixtureBoard();
    const puzzles = panelPuzzles(board);
    const g = board.find((x) => x.tag_group_id === gid)!;
    const before = groupCount(g, puzzles);
    const after = groupCount(g, applyPending(puzzles, board, ops));
    void mutate;
    return isOverfill(before, after);
  };
  it("PLUM -> EARTH asks (-1 -> -2)", () => expect(check(EARTH, [placeAdd(7, 6, EARTH)])).toBe(true));
  it("PLUM -> FIRE does not (1 -> 0)", () => expect(check(FIRE, [placeAdd(7, 6, FIRE)])).toBe(false));
  it("LIME -> WATER never asks (guess)", () => expect(check(WATER, [placeAdd(4, 4, WATER)])).toBe(false));
  it("PLUM -> SKY never asks (unknown)", () => expect(check(SKY, [placeAdd(7, 6, SKY)])).toBe(false));
  it("GRAPE -> EARTH (already there) does not", () => expect(check(EARTH, [placeAdd(11, 8, EARTH)])).toBe(false));
  it("P6 (unsolved) -> EARTH asks", () => {
    const retag: PendingOp = { kind: "retag", puzzleId: 6, groupId: EARTH, groupCode: "earth", mode: "add" };
    expect(check(EARTH, [retag])).toBe(true);
  });
  it("P2 gets its first answer, auto-placed on FIRE: 1 -> 1, no ask", () => {
    const board = fixtureBoard();
    const puzzles = panelPuzzles(board);
    const g = board.find((x) => x.tag_group_id === FIRE)!;
    const before = groupCount(g, puzzles);
    const after = structuredClone(puzzles);
    const p2 = after.find((p) => p.id === 2)!;
    p2.answers.push(ans(13, "PEAR2", [FIRE]));
    p2.solved = true;
    const c = groupCount(g, after);
    expect(c.need).toBe(1);
    expect(isOverfill(before, c)).toBe(false);
  });
  it("PLUM -> FIRE then LIME -> FIRE asks on the second (pending counted)", () => {
    const board = fixtureBoard();
    const puzzles = panelPuzzles(board);
    const g = board.find((x) => x.tag_group_id === FIRE)!;
    const first = applyPending(puzzles, board, [placeAdd(7, 6, FIRE)]);
    const both = applyPending(puzzles, board, [placeAdd(7, 6, FIRE), placeAdd(4, 4, FIRE)]);
    expect(isOverfill(groupCount(g, puzzles), groupCount(g, first))).toBe(false);
    expect(groupCount(g, first).need).toBe(0);
    expect(groupCount(g, both).need).toBe(-1);
    expect(isOverfill(groupCount(g, first), groupCount(g, both))).toBe(true);
  });
});

describe("formatExpected / formatNeed", () => {
  const c = (o: Partial<MetaCount>): MetaCount => ({
    groupId: 1, assigned: 0, pending: 0, expected: 5, confirmed: true, need: 2, ...o,
  });
  it("expected", () => {
    expect(formatExpected(c({ expected: 5 }))).toBe("5");
    expect(formatExpected(c({ expected: 6, confirmed: false }))).toBe("6?");
    expect(formatExpected(c({ expected: null, need: null }))).toBe("–");
  });
  it("need", () => {
    expect(formatNeed(c({ need: 2 }))).toBe("2");
    expect(formatNeed(c({ need: 2, confirmed: false }))).toBe("2?");
    expect(formatNeed(c({ expected: null, need: null }))).toBe("");
    expect(formatNeed(c({ need: -1 }))).toBe("1 over");
  });
});

describe("buildRows", () => {
  const opts = (filter: Parameters<typeof buildRows>[1]["filter"], find = "", col: "puzzle" | "answer" | "len" = "puzzle", dir: "asc" | "desc" = "asc") =>
    ({ filter, find, sort: { col, dir } });
  it("Unassigned filter: LIME, P6 (unsolved section), PLUM, PEACH", () => {
    const { puzzles } = setup();
    const r = buildRows(puzzles, opts({ kind: "unassigned" }));
    expect(keys(r.answers).sort()).toEqual(["a:14:11", "a:4:4", "a:7:6"]);
    expect(keys(r.unsolved)).toEqual(["p:6"]);
  });
  it("find is a case-insensitive substring on puzzle or answer", () => {
    const { puzzles } = setup();
    const r = buildRows(puzzles, opts({ kind: "unassigned" }, "li"));
    expect(keys(r.answers)).toEqual(["a:4:4"]);
    expect(r.unsolved).toEqual([]);
    expect(keys(buildRows(puzzles, opts({ kind: "unassigned" }, "p6")).unsolved)).toEqual(["p:6"]);
  });
  it("sort by len desc puts LEMON(5) before KIWI(4)", () => {
    const { puzzles } = setup();
    const r = buildRows(puzzles, opts({ kind: "all" }, "", "len", "desc"));
    const ids = keys(r.answers);
    expect(ids.indexOf("a:4:3")).toBeLessThan(ids.indexOf("a:1:1"));
    expect(rowOf(puzzles, "a:4:3").length).toBe(5);
  });
  it("a puzzle with one placed and one excluded answer: 2 rows under All, 0 under Unassigned", () => {
    const { puzzles } = setup();
    const p = structuredClone(puzzles);
    const p4 = p.find((x) => x.id === 4)!;
    p4.answers[1] = ans(4, "LIME", [], true);
    const all = buildRows(p, opts({ kind: "all" }));
    expect(keys(all.answers).filter((k) => k.startsWith("a:4:")).sort()).toEqual(["a:4:3", "a:4:4"]);
    const un = buildRows(p, opts({ kind: "unassigned" }));
    expect(keys(un.answers).filter((k) => k.startsWith("a:4:"))).toEqual([]);
  });
  it("completed puzzles, and puzzles with no answers that are matched, are handled", () => {
    const { puzzles } = setup();
    const all = [...buildRows(puzzles, opts({ kind: "all" })).answers, ...buildRows(puzzles, opts({ kind: "all" })).unsolved];
    expect(keys(all)).not.toContain("p:10");
    expect(keys(all)).not.toContain("a:100:12");
    expect(rowOf(puzzles, "p:2")).toMatchObject({ state: "assigned", metaIds: [FIRE], solved: false });
    expect(rowOf(puzzles, "p:9").state).toBe("excluded");
  });
  it("feedsNothing and meta filters", () => {
    const { puzzles } = setup();
    expect(keys(buildRows(puzzles, opts({ kind: "feedsNothing" })).answers).sort()).toEqual(["a:8:7"]);
    expect(keys(buildRows(puzzles, opts({ kind: "feedsNothing" })).unsolved)).toEqual(["p:9"]);
    const fire = buildRows(puzzles, opts({ kind: "meta", groupId: FIRE }));
    expect(keys(fire.answers).sort()).toEqual(["a:1:1", "a:3:2", "a:4:3"]);
    expect(keys(fire.unsolved)).toEqual(["p:2"]);
  });
});

describe("opFor (what a tap does)", () => {
  const FIRE_T = { kind: "meta" as const, groupId: FIRE, groupCode: "fire" };
  const WATER_T = { kind: "meta" as const, groupId: WATER, groupCode: "water" };
  it("unassigned answer -> meta: place add", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "a:4:4"), FIRE_T, puzzles)).toEqual([placeAdd(4, 4, FIRE)]);
  });
  it("placed answer -> another meta: place only", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "a:1:1"), WATER_T, puzzles)).toEqual([{ ...placeAdd(1, 1, WATER), mode: "only" }]);
  });
  it("answer -> Feeds nothing", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "a:4:4"), { kind: "feedsNothing" }, puzzles))
      .toEqual([{ kind: "feedsNothing", puzzleId: 4, answerId: 4, on: true }]);
  });
  it("placed answer -> Back to unassigned: clearAnswer", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "a:1:1"), { kind: "unassign" }, puzzles))
      .toEqual([{ kind: "clearAnswer", puzzleId: 1, answerId: 1 }]);
  });
  it("excluded answer -> Back to unassigned: clearAnswer + feedsNothing off", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "a:8:7"), { kind: "unassign" }, puzzles)).toEqual([
      { kind: "clearAnswer", puzzleId: 8, answerId: 7 },
      { kind: "feedsNothing", puzzleId: 8, answerId: 7, on: false },
    ]);
  });
  it("unsolved untagged puzzle -> meta: retag add", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "p:6"), FIRE_T, puzzles))
      .toEqual([{ kind: "retag", puzzleId: 6, groupId: FIRE, groupCode: "fire", mode: "add" }]);
  });
  it("unsolved matched puzzle -> another meta: retag move", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "p:2"), WATER_T, puzzles))
      .toEqual([{ kind: "retag", puzzleId: 2, groupId: WATER, groupCode: "water", mode: "move" }]);
  });
  it("unsolved puzzle -> Feeds nothing: whole-puzzle feedsNothing", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "p:6"), { kind: "feedsNothing" }, puzzles))
      .toEqual([{ kind: "feedsNothing", puzzleId: 6, answerId: null, on: true }]);
  });
  it("unsolved matched / excluded puzzle -> Back to unassigned", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "p:2"), { kind: "unassign" }, puzzles))
      .toEqual([{ kind: "retag", puzzleId: 2, groupId: FIRE, groupCode: "fire", mode: "remove" }]);
    expect(opFor(rowOf(puzzles, "p:9"), { kind: "unassign" }, puzzles))
      .toEqual([{ kind: "feedsNothing", puzzleId: 9, answerId: null, on: false }]);
  });
});

describe("inverseOps", () => {
  it("previously unassigned answer: clearAnswer", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "a:4:4"), puzzles, board)).toEqual([{ kind: "clearAnswer", puzzleId: 4, answerId: 4 }]);
  });
  it("answer moved off FIRE: place only FIRE", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "a:1:1"), puzzles, board))
      .toEqual([{ ...placeAdd(1, 1, FIRE), mode: "only" }]);
  });
  it("answer on two metas: no undo", () => {
    const { board, puzzles } = setup();
    const p = structuredClone(puzzles);
    p.find((x) => x.id === 1)!.answers[0].placements = [FIRE, WATER];
    expect(inverseOps(rowOf(p, "a:1:1"), p, board)).toBeNull();
  });
  it("excluded answer: no undo", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "a:8:7"), puzzles, board)).toBeNull();
  });
  it("puzzle row matched to one meta: retag move back", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "p:2"), puzzles, board))
      .toEqual([{ kind: "retag", puzzleId: 2, groupId: FIRE, groupCode: "fire", mode: "move" }]);
  });
  it("puzzle row previously unassigned: retag remove of what it is on now", () => {
    const { board, puzzles } = setup();
    const row = rowOf(puzzles, "p:6");
    const after = applyPending(puzzles, board, opFor(row, { kind: "meta", groupId: EARTH, groupCode: "earth" }, puzzles));
    expect(inverseOps(row, after, board))
      .toEqual([{ kind: "retag", puzzleId: 6, groupId: EARTH, groupCode: "earth", mode: "remove" }]);
  });
});

describe("applyPending", () => {
  it("does not mutate its inputs", () => {
    const { board, puzzles } = setup();
    const p0 = structuredClone(puzzles);
    const b0 = structuredClone(board);
    applyPending(puzzles, board, [
      placeAdd(7, 6, FIRE),
      { kind: "clearAnswer", puzzleId: 1, answerId: 1 },
      { kind: "feedsNothing", puzzleId: 6, answerId: null, on: true },
      { kind: "retag", puzzleId: 2, groupId: WATER, groupCode: "water", mode: "move" },
    ]);
    expect(puzzles).toEqual(p0);
    expect(board).toEqual(b0);
  });
  it("place add / only", () => {
    const { board, puzzles } = setup();
    const out = applyPending(puzzles, board, [placeAdd(1, 1, WATER)]);
    expect(out.find((p) => p.id === 1)!.answers[0].placements).toEqual([FIRE, WATER]);
    expect(out.find((p) => p.id === 1)!.rounds.map((r) => r.id)).toEqual([FIRE, WATER]);
    const only = applyPending(puzzles, board, [{ ...placeAdd(1, 1, WATER), mode: "only" }]);
    expect(only.find((p) => p.id === 1)!.answers[0].placements).toEqual([WATER]);
  });
  it("place clears no_meta on answer and puzzle", () => {
    const { board, puzzles } = setup();
    const out = applyPending(puzzles, board, [placeAdd(8, 7, FIRE)]);
    expect(out.find((p) => p.id === 8)!.answers[0]).toMatchObject({ no_meta: false, placements: [FIRE] });
  });
  it("feedsNothing: answer and whole puzzle", () => {
    const { board, puzzles } = setup();
    const out = applyPending(puzzles, board, [
      { kind: "feedsNothing", puzzleId: 1, answerId: 1, on: true },
      { kind: "feedsNothing", puzzleId: 6, answerId: null, on: true },
    ]);
    expect(out.find((p) => p.id === 1)!.answers[0]).toMatchObject({ no_meta: true, placements: [] });
    expect(out.find((p) => p.id === 6)!.no_meta).toBe(true);
  });
  it("retag add / move / remove", () => {
    const { board, puzzles } = setup();
    const retag = (mode: "add" | "move" | "remove", groupId: number): PendingOp =>
      ({ kind: "retag", puzzleId: 5, groupId, groupCode: NAMES[groupId].toLowerCase(), mode });
    const ids = (ops: PendingOp[]) => applyPending(puzzles, board, ops).find((p) => p.id === 5)!.rounds.map((r) => r.id);
    expect(ids([retag("add", FIRE)])).toEqual([WATER, SKY, FIRE]);
    expect(ids([retag("move", FIRE)])).toEqual([FIRE]);
    expect(ids([retag("remove", WATER)])).toEqual([SKY]);
    const moved = applyPending(puzzles, board, [retag("move", FIRE)]).find((p) => p.id === 5)!.rounds[0];
    expect(moved).toEqual({ id: FIRE, name: "Fire", group_code: "fire", is_target_of: false, edges: ["feeds"], group_type: "Metapuzzle" });
  });
});
