import { describe, expect, it } from "vitest";
import type { BoardGroup, GivenAnswer, MiniPuzzle, Puzzle } from "../types";
import {
  DEFAULT_SCOPE, scopeFor,
  allMatchRows, applyPending, buildRows, canUnassign, givenCount, inverseGroupOps, memberCount, plainGroups, checkExpectedInput, effectiveExpected, expectMinimum, headerProgress, formatExpected, formatNeed, groupCount, huntTotals, inverseOps,
  expectEditAction, isOnMeta, isOverfill, listedMetas, memberBadge, miniBadges, metaKind, miniTotal, overfillFor, overfillPrompt, opFor, panelPuzzles, reconcileSelection,
  canAlsoFeed, removeOps, retagParams, selectionHint, tapResult,
  type Selection,
  type MatchRow, type MetaCount, type PendingOp,
} from "./matching";

import { EARTH, FIRE, HOLD, NAMES, SKY, SUN, WATER, ans, edgeShapesFixture, fixtureBoard, fixturePuzzles, metaKindFixture, mk, rd } from "./matchingFixture";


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
  it("lists SUN, fed only by a target puzzle (ruling 1e, 2026-12-11)", () => {
    const { board, puzzles } = setup();
    expect(listedMetas(board, puzzles).map((g) => g.name)).toEqual(["Fire", "Water", "Sky", "Earth", "Sun"]);
  });
  it("follows the board's kind, not only the stored type", () => {
    const { board, puzzles } = setup();
    const fire = board.find((g) => g.name === "Fire")!;
    // Informs-only members: the board calls it a capstone, so it is not listed.
    const informsOnly = puzzles.map((p) => ({
      ...p, rounds: p.rounds.map((r) => (r.id === fire.tag_group_id && !r.is_target_of ? { ...r, edges: ["informs"] } : r)),
    }));
    expect(metaKind(fire, informsOnly)).toBe("capstone");
    expect(listedMetas(board, informsOnly).map((g) => g.name)).not.toContain("Fire");
    // Stored Capstone with feeds members: the board calls it a meta.
    expect(metaKind({ ...fire, group_type: "Capstone" }, puzzles)).toBe("meta");
    expect(metaKind({ ...fire, group_type: "Runaround" }, puzzles)).toBe("runaround");
    expect(metaKind({ ...fire, group_type: "Capstone" }, [])).toBe("capstone");
  });
});

describe("metaKind: self-feed and mixed feeders (S2/M6, mirrors tests/test_matching.py)", () => {
  const kindOf = (id: number) => {
    const { board, puzzles } = metaKindFixture();
    return metaKind(board.find((g) => g.tag_group_id === id)!, puzzles);
  };
  it("a self-feeding target alone is a meta, not a metameta (M6)", () => expect(kindOf(FIRE)).toBe("meta"));
  it("ordinary feeders plus one sub-meta is a meta", () => expect(kindOf(WATER)).toBe("meta"));
  it("a plain meta", () => expect(kindOf(SKY)).toBe("meta"));
  it("only sub-metas: metameta", () => expect(kindOf(SUN)).toBe("metameta"));
  it("a self-feed plus one sub-meta: metameta", () => expect(kindOf(EARTH)).toBe("metameta"));
  it("a Capstone-typed self-feed alone falls back to the stored type", () => expect(kindOf(HOLD)).toBe("capstone"));
  it("listedMetas takes the self-feed and the mixed meta", () => {
    const { board, puzzles } = metaKindFixture();
    expect(listedMetas(board, puzzles).map((g) => g.tag_group_id)).toEqual([FIRE, WATER, SKY, SUN, EARTH]);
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
  // A target puzzle's answer counts like any puzzle's (user, 2026-12-10/11); mirrors
  // tests/test_matching.py.
  it("SUN: M1, Fire's target, has EMBER placed there", () => {
    expect(countOf(SUN)).toMatchObject({ assigned: 1, pending: 0, expected: 3, confirmed: true, need: 2 });
  });
  it("an unsolved target puzzle tagged feeds is pending", () => {
    const puzzles = [...fixturePuzzles(), mk(102, "M2", { is_meta: true, rounds: [rd(WATER, ["target"], true), rd(SUN, ["feeds"])] })];
    expect(countOf(SUN, fixtureBoard(puzzles))).toMatchObject({ assigned: 1, pending: 1, need: 1 });
  });
  it("a target puzzle feeding its own group counts there", () => {
    const puzzles = fixturePuzzles().map((p) => (p.id !== 100 ? p : {
      ...p, answers: [...p.answers, ans(13, "ASH", [FIRE])],
      rounds: [rd(FIRE, ["target", "feeds"], true), rd(SUN, ["feeds"])],
    }));
    expect(countOf(FIRE, fixtureBoard(puzzles))).toMatchObject({ assigned: 4, pending: 1, need: 0 });
  });
  it("hunt totals", () => {
    const { board, puzzles } = setup();
    // Fire 1 + Water 5 + Sun 2 (Sun is listed since ruling 1e).
    expect(huntTotals(board, puzzles)).toEqual({ stillNeeded: 8, unassigned: 4 });
  });
});

describe("isOverfill (spec table)", () => {
  const check = (gid: number, ops: PendingOp[]) => {
    const board = fixtureBoard();
    const puzzles = panelPuzzles(board);
    const g = board.find((x) => x.tag_group_id === gid)!;
    const before = groupCount(g, puzzles);
    const after = groupCount(g, applyPending(puzzles, board, ops));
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
  it("pinned rows come first in each section, the sort applying within them", () => {
    const { puzzles } = setup();
    for (const dir of ["asc", "desc"] as const) {
      const plain = buildRows(puzzles, opts({ kind: "all" }, "", "puzzle", dir));
      const [a, u] = [keys(plain.answers), keys(plain.unsolved)];
      expect(a.length).toBeGreaterThan(3);
      expect(u.length).toBeGreaterThan(1);
      const pinned = new Set([a[1], a[a.length - 1], u[u.length - 1]]);
      const r = buildRows(puzzles, { ...opts({ kind: "all" }, "", "puzzle", dir), pinned });
      expect(keys(r.answers)).toEqual([a[1], a[a.length - 1], a[0], ...a.slice(2, -1)]);
      expect(keys(r.unsolved)).toEqual([u[u.length - 1], ...u.slice(0, -1)]);
    }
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
    // A meta's answer is listed under All since 2026-12-09 (was: never in the panel).
    expect(keys(all)).toContain("a:100:12");
    expect(rowOf(puzzles, "p:2")).toMatchObject({ state: "assigned", metaIds: [FIRE], solved: false });
    expect(rowOf(puzzles, "p:9").state).toBe("excluded");
  });
  // The Show control (ruling 1f, 2026-12-11) replaces the Metas filter (user, 2026-12-09):
  // the same rows, but as a scope that combines with any filter.
  it("scope targets: a target puzzle's rows only, placed or not; scope others: the rest", () => {
    const { puzzles } = setup();
    const p = structuredClone(puzzles);
    // M1 (the meta of Fire) gets a second answer, unplaced.
    p.find((x) => x.id === 100)!.answers.push(ans(13, "ASH"));
    const targets = buildRows(p, { ...opts({ kind: "all" }), scope: "targets" });
    expect(keys(targets.answers).sort()).toEqual(["a:100:12", "a:100:13"]);
    expect(targets.unsolved).toEqual([]);
    expect(rowOf(p, "a:100:13")).toMatchObject({ state: "unassigned", isMeta: true, targetOf: "Fire" });
    expect(rowOf(p, "a:1:1")).toMatchObject({ isMeta: false, targetOf: null });
    // It combines with a filter: only the unplaced one is Unassigned.
    expect(keys(buildRows(p, { ...opts({ kind: "unassigned" }), scope: "targets" }).answers)).toEqual(["a:100:13"]);
    const others = buildRows(p, { ...opts({ kind: "all" }), scope: "others" });
    expect(keys([...others.answers, ...others.unsolved]).some((k) => k.startsWith("a:100:"))).toBe(false);
    expect(keys(others.answers)).toContain("a:1:1");
    // No scope and scope "all" are the same list.
    expect(keys(buildRows(p, { ...opts({ kind: "all" }), scope: "all" }).answers)).toEqual(keys(buildRows(p, opts({ kind: "all" })).answers));
  });
  it("Show narrows Unassigned and All; a list opened from a count shows every row it counted", () => {
    expect(DEFAULT_SCOPE).toBe("others");
    expect(scopeFor({ kind: "unassigned" }, "others")).toBe("others");
    expect(scopeFor({ kind: "all" }, "targets")).toBe("targets");
    expect(scopeFor({ kind: "feedsNothing" }, "others")).toBe("all");
    expect(scopeFor({ kind: "meta", groupId: FIRE }, "others")).toBe("all");
  });
  it("a meta's unplaced answer is Unassigned and counted; a feeds-nothing one is under Feeds nothing", () => {
    // Fully the same as any puzzle (ruling 1c, 2026-12-11; was: never Unassigned).
    const { board, puzzles } = setup();
    const p = structuredClone(puzzles);
    const m1 = p.find((x) => x.id === 100)!;
    m1.answers.push(ans(13, "ASH"), ans(14, "SOOT", [], true));
    expect(keys(buildRows(p, opts({ kind: "unassigned" })).answers)).toContain("a:100:13");
    expect(keys(buildRows(p, opts({ kind: "unassigned" })).answers)).not.toContain("a:100:14");
    expect(keys(buildRows(p, opts({ kind: "feedsNothing" })).answers)).toContain("a:100:14");
    expect(keys(buildRows(p, opts({ kind: "feedsNothing" })).answers)).not.toContain("a:100:13");
    expect(huntTotals(board, p).unassigned).toBe(huntTotals(board, puzzles).unassigned + 1);
    // All lists both.
    expect(keys(buildRows(p, opts({ kind: "all" })).answers)).toEqual(expect.arrayContaining(["a:100:13", "a:100:14"]));
  });
  it("an unsolved meta is a placeholder row: unassigned with no feeds tag, assigned with one", () => {
    const puzzles = [
      ...fixturePuzzles(),
      mk(102, "M2", { is_meta: true, rounds: [rd(WATER, ["target"], true), rd(SUN, ["feeds"])] }),
      mk(103, "M3", { is_meta: true, rounds: [rd(SKY, ["target"], true)] }),
    ];
    const board = fixtureBoard(puzzles);
    expect(rowOf(puzzles, "p:102")).toMatchObject({ state: "assigned", metaIds: [SUN], isMeta: true });
    expect(rowOf(puzzles, "p:103")).toMatchObject({ state: "unassigned", metaIds: [], isMeta: true });
    expect(keys(buildRows(puzzles, opts({ kind: "unassigned" })).unsolved)).toContain("p:103");
    expect(huntTotals(board, puzzles).unassigned).toBe(huntTotals(fixtureBoard(), fixturePuzzles()).unassigned + 1);
  });
  it("a meta answer placed on a metameta shows under that meta's filter", () => {
    const { puzzles } = setup();
    expect(keys(buildRows(puzzles, opts({ kind: "meta", groupId: SUN })).answers)).toEqual(["a:100:12"]);
  });
  it("tapping a meta's answer then a meta places it there, like a feeder's", () => {
    const { puzzles } = setup();
    const p = structuredClone(puzzles);
    p.find((x) => x.id === 100)!.answers.push(ans(13, "ASH"));
    const row = rowOf(p, "a:100:13");
    expect(opFor(row, { kind: "meta", groupId: FIRE, groupCode: "fire" }, p)).toEqual([
      { kind: "place", puzzleId: 100, answerId: 13, groupId: FIRE, groupCode: "fire", mode: "add" },
    ]);
  });
  it("a meta's answer can be marked feeds nothing from the panel (user, 2026-12-10)", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "a:100:12"), { kind: "feedsNothing" }, puzzles)).toEqual([
      { kind: "feedsNothing", puzzleId: 100, answerId: 12, on: true },
    ]);
  });
  it("feedsNothing and meta filters", () => {
    const { puzzles } = setup();
    expect(keys(buildRows(puzzles, opts({ kind: "feedsNothing" })).answers).sort()).toEqual(["a:8:7"]);
    expect(keys(buildRows(puzzles, opts({ kind: "feedsNothing" })).unsolved)).toEqual(["p:9"]);
    const fire = buildRows(puzzles, opts({ kind: "meta", groupId: FIRE }));
    expect(keys(fire.answers).sort()).toEqual(["a:1:1", "a:3:2", "a:4:3"]);
    expect(keys(fire.unsolved)).toEqual(["p:2"]);
  });
  it("a feeds tag to a group whose target was removed is a plain group's, not a meta's (eligible_targets)", () => {
    const board = fixtureBoard();
    board.find((g) => g.tag_group_id === FIRE)!.target_puzzle_id = 0;
    const p = panelPuzzles(board);
    const o = { filter: { kind: "all" } as const, find: "", sort: { col: "puzzle" as const, dir: "asc" as const } };
    const row = (b?: typeof board) => [...buildRows(p, { ...o, board: b }).unsolved].find((r) => r.key === "p:2")!;
    expect(row().state).toBe("assigned");
    // Was "unassigned": being in a plain group is enough now (user, 2026-12-27).
    expect(row(board)).toMatchObject({ state: "assigned", metaIds: [], groupIds: [FIRE] });
  });
});

describe("plain groups (user, 2026-12-27)", () => {
  const HOLD_T = { kind: "group" as const, groupId: HOLD, groupCode: "hold" };
  const EMPTY = 7;
  /** The spec fixture, with `inHold` in the plain group Hold and a second, empty, plain group. */
  const withGroups = (inHold: number[]) => {
    const puzzles = fixturePuzzles().map((p) => (inHold.includes(p.id) ? { ...p, rounds: [...p.rounds, rd(HOLD, ["none"])] } : p));
    const board = fixtureBoard(puzzles);
    const plain = (id: number, name: string): BoardGroup => ({
      ...board[0], tag_group_id: id, name, group_code: name.toLowerCase(), group_type: "Group", target_puzzle_id: 0,
      expected_feeding_answers: null, puzzles: puzzles.filter((p) => p.rounds.some((r) => r.id === id)),
    });
    board.push(plain(HOLD, "Hold"), plain(EMPTY, "Empty"));
    return { puzzles, board };
  };
  const row = (f: { puzzles: Puzzle[]; board: BoardGroup[] }, key: string) =>
    allMatchRows(f.puzzles, f.board).find((r) => r.key === key)!;
  const rounds = (ps: Puzzle[], id: number) => ps.find((p) => p.id === id)!.rounds.map((r) => ({ id: r.id, edges: r.edges }));

  it("a row in one is assigned; a placed answer keeps its meta, and feeds nothing stays", () => {
    const f = withGroups([4, 6, 7, 8]);
    expect(row(f, "p:6")).toMatchObject({ state: "assigned", metaIds: [], groupIds: [HOLD] });
    expect(row(f, "a:4:4")).toMatchObject({ state: "assigned", metaIds: [], groupIds: [HOLD] });
    expect(row(f, "a:4:3")).toMatchObject({ state: "assigned", metaIds: [FIRE] });
    expect(row(f, "a:8:7").state).toBe("excluded");
    expect(huntTotals(f.board, f.puzzles).unassigned).toBe(1); // PEACH alone is left
  });
  it("lists them with their members, apart from the metas", () => {
    const f = withGroups([4, 6]);
    expect(plainGroups(f.board).map((g) => [g.name, memberCount(g, f.puzzles)])).toEqual([["Hold", 2], ["Empty", 0]]);
    expect(listedMetas(f.board, f.puzzles).map((g) => g.name)).not.toContain("Hold");
  });
  it("a tap puts the whole puzzle in, keeps its placements, and Undo takes only the group away", () => {
    const f = withGroups([]);
    const lime = row(f, "a:4:4");
    const ops = opFor(lime, HOLD_T, f.puzzles);
    expect(ops).toEqual([{ kind: "retag", puzzleId: 4, groupId: HOLD, groupCode: "hold", mode: "add", plain: true }]);
    const after = applyPending(f.puzzles, f.board, ops);
    expect(rounds(after, 4)).toEqual([{ id: FIRE, edges: ["feeds"] }, { id: WATER, edges: ["feeds"] }, { id: HOLD, edges: ["none"] }]);
    expect(after.find((p) => p.id === 4)!.answers.map((a) => a.placements)).toEqual([[FIRE], []]);
    const back = applyPending(after, f.board, inverseGroupOps(lime, HOLD, "hold", f.board)!);
    expect(back).toEqual(f.puzzles);
  });
  it("a tap on another plain group moves it, and Undo moves it back", () => {
    const f = withGroups([6]);
    const p6 = row(f, "p:6");
    const ops = opFor(p6, { kind: "group", groupId: EMPTY, groupCode: "empty" }, f.puzzles);
    expect(ops).toMatchObject([{ groupId: EMPTY, mode: "move" }]);
    const after = applyPending(f.puzzles, f.board, ops);
    expect(rounds(after, 6)).toEqual([{ id: EMPTY, edges: ["none"] }]);
    expect(rounds(applyPending(after, f.board, inverseGroupOps(p6, EMPTY, "empty", f.board)!), 6)).toEqual([{ id: HOLD, edges: ["none"] }]);
  });
  it("a tap on a meta leaves the group alone: added, not moved; Undo goes back to the group", () => {
    const f = withGroups([7]);
    const plum = row(f, "a:7:6");
    const ops = opFor(plum, { kind: "meta", groupId: FIRE, groupCode: "fire" }, f.puzzles);
    expect(ops).toMatchObject([{ kind: "place", mode: "add" }]);
    const after = applyPending(f.puzzles, f.board, ops);
    expect(rounds(after, 7)).toEqual([{ id: HOLD, edges: ["none"] }, { id: FIRE, edges: ["feeds"] }]);
    const back = applyPending(after, f.board, inverseOps(plum, f.puzzles, after, f.board)!);
    expect(rounds(back, 7)).toEqual([{ id: HOLD, edges: ["none"] }]);
  });
  it("its own group takes it out; there is nothing to send back to unassigned", () => {
    const f = withGroups([6]);
    const p6 = row(f, "p:6");
    expect(isOnMeta(p6, HOLD)).toBe(true);
    expect(canUnassign(p6)).toBe(false);
    expect(canUnassign(row(f, "a:1:1"))).toBe(true);
    const ops = removeOps(p6, HOLD, "hold");
    expect(rounds(applyPending(f.puzzles, f.board, ops), 6)).toEqual([]);
  });
  it("fill mode works on an empty group, whose code no puzzle carries", () => {
    const f = withGroups([]);
    const sel: Selection = { kind: "fill", groupId: EMPTY };
    expect(tapResult(sel, { kind: "row", row: row(f, "p:6") }, f.puzzles, f.board)).toEqual({
      sel, ops: [{ kind: "retag", puzzleId: 6, groupId: EMPTY, groupCode: "empty", mode: "add", plain: true }],
    });
  });
  it("an add asks for a none edge; a remove takes the whole tag; a move keeps the default", () => {
    const op = (mode: "add" | "move" | "remove") => ({ kind: "retag" as const, puzzleId: 6, groupId: HOLD, groupCode: "hold", mode, plain: true });
    expect(retagParams(op("add"))).toEqual({ puzzleId: 6, metaCode: "hold", mode: "add", edge: "none" });
    expect(retagParams(op("remove"))).toEqual({ puzzleId: 6, metaCode: "hold", mode: "remove" });
    expect(retagParams(op("move"))).toEqual({ puzzleId: 6, metaCode: "hold", mode: "move" });
  });
});

it("the Unassigned total follows the Show control", () => {
  const puzzles = fixturePuzzles().map((p) => (p.id === 100 ? { ...p, answers: [...p.answers, ans(13, "ASH")] } : p));
  const board = fixtureBoard(puzzles);
  const n = (scope?: "all" | "targets" | "others") => huntTotals(board, puzzles, scope).unassigned;
  expect([n(), n("all"), n("targets"), n("others")]).toEqual([5, 5, 1, 4]);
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
  it("re-tapping the meta an answer is already on is a no-op (does not strip its other placements)", () => {
    const { puzzles } = setup();
    const p = structuredClone(puzzles);
    p.find((x) => x.id === 1)!.answers[0].placements = [FIRE, WATER];
    expect(opFor(rowOf(p, "a:1:1"), FIRE_T, p)).toEqual([]);
    expect(opFor(rowOf(p, "a:1:1"), WATER_T, p)).toEqual([]);
    expect(tapResult({ kind: "fill", groupId: FIRE }, { kind: "row", row: rowOf(p, "a:1:1") }, p).ops).toEqual([]);
  });
  it("re-tapping the meta an unsolved puzzle already feeds is a no-op", () => {
    const { puzzles } = setup();
    expect(opFor(rowOf(puzzles, "p:2"), FIRE_T, puzzles)).toEqual([]);
  });
});

describe("inverseOps", () => {
  it("previously unassigned answer: clearAnswer", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "a:4:4"), puzzles, puzzles, board)).toEqual([{ kind: "clearAnswer", puzzleId: 4, answerId: 4 }]);
  });
  it("answer moved off FIRE: place only FIRE", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "a:1:1"), puzzles, puzzles, board))
      .toEqual([{ ...placeAdd(1, 1, FIRE), mode: "only" }]);
  });
  it("answer on two metas: no undo", () => {
    const { board, puzzles } = setup();
    const p = structuredClone(puzzles);
    p.find((x) => x.id === 1)!.answers[0].placements = [FIRE, WATER];
    expect(inverseOps(rowOf(p, "a:1:1"), p, p, board)).toBeNull();
  });
  it("excluded answer: no undo", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "a:8:7"), puzzles, puzzles, board)).toBeNull();
  });
  it("puzzle row matched to one meta: retag move back", () => {
    const { board, puzzles } = setup();
    expect(inverseOps(rowOf(puzzles, "p:2"), puzzles, puzzles, board))
      .toEqual([{ kind: "retag", puzzleId: 2, groupId: FIRE, groupCode: "fire", mode: "move" }]);
  });
  it("puzzle row previously unassigned: retag remove of what it is on now", () => {
    const { board, puzzles } = setup();
    const row = rowOf(puzzles, "p:6");
    const after = applyPending(puzzles, board, opFor(row, { kind: "meta", groupId: EARTH, groupCode: "earth" }, puzzles));
    expect(inverseOps(row, puzzles, after, board))
      .toEqual([{ kind: "retag", puzzleId: 6, groupId: EARTH, groupCode: "earth", mode: "remove" }]);
  });
  it("placing an unassigned answer of an untagged puzzle: Undo also removes the feeds tag it added", () => {
    const { board, puzzles } = setup();
    const row = rowOf(puzzles, "a:7:6"); // PLUM, P7 has no tags
    const ops = opFor(row, { kind: "meta", groupId: EARTH, groupCode: "earth" }, puzzles);
    const after = applyPending(puzzles, board, ops);
    const inv = inverseOps(row, puzzles, after, board)!;
    expect(inv).toEqual([
      { kind: "clearAnswer", puzzleId: 7, answerId: 6 },
      { kind: "retag", puzzleId: 7, groupId: EARTH, groupCode: "earth", mode: "remove" },
    ]);
    // Applying tap then Undo restores the counts.
    const back = applyPending(after, board, inv);
    const g = board.find((x) => x.tag_group_id === EARTH)!;
    expect(groupCount(g, back)).toEqual(groupCount(g, puzzles));
    expect(back.find((p) => p.id === 7)!.rounds).toEqual([]);
  });
  it("placing an unassigned answer of a puzzle already tagged to that meta: Undo only clears", () => {
    const { board, puzzles } = setup();
    const row = rowOf(puzzles, "a:4:4"); // LIME, P4 already feeds FIRE (placement not effective)
    const after = applyPending(puzzles, board, opFor(row, { kind: "meta", groupId: FIRE, groupCode: "fire" }, puzzles));
    expect(inverseOps(row, puzzles, after, board)).toEqual([{ kind: "clearAnswer", puzzleId: 4, answerId: 4 }]);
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
  it("place only: a meta the moved answer left empty loses the puzzle; one still holding an answer keeps it", () => {
    const { board, puzzles } = setup();
    // P4: LEMON on Fire, LIME unplaced, tagged Fire + Water. Moving LEMON to Water empties Fire.
    const moved = applyPending(puzzles, board, [{ ...placeAdd(4, 3, WATER), mode: "only" }]).find((p) => p.id === 4)!;
    expect(moved.rounds.map((r) => r.id)).toEqual([WATER]);
    // Add (not a move) keeps Fire.
    const added = applyPending(puzzles, board, [placeAdd(4, 3, WATER)]).find((p) => p.id === 4)!;
    expect(added.rounds.map((r) => r.id)).toEqual([FIRE, WATER]);
  });
  it("place clears feeds_nothing on answer and puzzle", () => {
    const { board, puzzles } = setup();
    const out = applyPending(puzzles, board, [placeAdd(8, 7, FIRE)]);
    expect(out.find((p) => p.id === 8)!.answers[0]).toMatchObject({ feeds_nothing: false, placements: [FIRE] });
  });
  it("feedsNothing: answer and whole puzzle", () => {
    const { board, puzzles } = setup();
    const out = applyPending(puzzles, board, [
      { kind: "feedsNothing", puzzleId: 1, answerId: 1, on: true },
      { kind: "feedsNothing", puzzleId: 6, answerId: null, on: true },
    ]);
    expect(out.find((p) => p.id === 1)!.answers[0]).toMatchObject({ feeds_nothing: true, placements: [] });
    expect(out.find((p) => p.id === 6)!.feeds_nothing).toBe(true);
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
  it("retag add/move of a solved puzzle places all its answers there and clears feeds_nothing (tag_with_edge feeds)", () => {
    const { board, puzzles } = setup();
    const retag = (mode: "add" | "move", puzzleId: number): PendingOp =>
      ({ kind: "retag", puzzleId, groupId: EARTH, groupCode: "earth", mode });
    const plum = applyPending(puzzles, board, [retag("move", 7)]).find((p) => p.id === 7)!;
    expect(plum.answers[0].placements).toEqual([EARTH]);
    // an excluded puzzle (and its answers) is un-excluded
    const nine = applyPending(puzzles, board, [retag("add", 9)]).find((p) => p.id === 9)!;
    expect(nine.feeds_nothing).toBe(false);
    const date = applyPending(puzzles, board, [retag("add", 8)]).find((p) => p.id === 8)!;
    expect(date.answers[0]).toMatchObject({ feeds_nothing: false, placements: [EARTH] });
  });
  it("retag move unplaces answers from the swept feeds groups; add keeps them", () => {
    const { board, puzzles } = setup();
    const mv = applyPending(puzzles, board, [{ kind: "retag", puzzleId: 4, groupId: EARTH, groupCode: "earth", mode: "move" }])
      .find((p) => p.id === 4)!;
    expect(mv.rounds.map((r) => r.id)).toEqual([EARTH]);
    expect(mv.answers.map((a) => a.placements)).toEqual([[EARTH], [EARTH]]);
    const add = applyPending(puzzles, board, [{ kind: "retag", puzzleId: 4, groupId: EARTH, groupCode: "earth", mode: "add" }])
      .find((p) => p.id === 4)!;
    // P4 is multi-answer: LEMON is already on Fire, so only LIME joins Earth
    // (place_on_join; user, 2026-12-06 -- previously every answer joined).
    expect(add.answers.map((a) => a.placements)).toEqual([[FIRE], [EARTH]]);
  });
  it("retag move of a multi-answer puzzle brings a feeds-nothing answer too (review 2026-12-08)", () => {
    const { board, puzzles } = setup();
    const multi = structuredClone(puzzles);
    multi.find((p) => p.id === 4)!.answers[1].feeds_nothing = true;
    const four = applyPending(multi, board, [{ kind: "retag", puzzleId: 4, groupId: EARTH, groupCode: "earth", mode: "move" }])
      .find((p) => p.id === 4)!;
    expect(four.answers.map((a) => a.placements)).toEqual([[EARTH], [EARTH]]);
    expect(four.answers[1].feeds_nothing).toBe(false);
  });
  it("retag add of a multi-answer puzzle keeps a feeds-nothing answer out; single-answer joins both", () => {
    const { board, puzzles } = setup();
    const multi = structuredClone(puzzles);
    multi.find((p) => p.id === 4)!.answers[1].feeds_nothing = true;
    const four = applyPending(multi, board, [{ kind: "retag", puzzleId: 4, groupId: EARTH, groupCode: "earth", mode: "add" }])
      .find((p) => p.id === 4)!;
    expect(four.answers.map((a) => [a.placements, a.feeds_nothing])).toEqual([[[FIRE], false], [[], true]]);
    const one = applyPending(puzzles, board, [{ kind: "retag", puzzleId: 1, groupId: EARTH, groupCode: "earth", mode: "add" }])
      .find((p) => p.id === 1)!;
    expect(one.answers[0].placements).toEqual([FIRE, EARTH]);
  });
  it("retag remove unplaces the answers from that group", () => {
    const { board, puzzles } = setup();
    const out = applyPending(puzzles, board, [{ kind: "retag", puzzleId: 1, groupId: FIRE, groupCode: "fire", mode: "remove" }])
      .find((p) => p.id === 1)!;
    expect(out.rounds).toEqual([]);
    expect(out.answers[0].placements).toEqual([]);
  });
  it("puzzle feedsNothing on drops its feeds tags (and placements); off leaves rounds alone", () => {
    const { board, puzzles } = setup();
    const on = applyPending(puzzles, board, [{ kind: "feedsNothing", puzzleId: 2, answerId: null, on: true }])
      .find((p) => p.id === 2)!;
    expect(on.rounds).toEqual([]);
    expect(on.feeds_nothing).toBe(true);
    // pending(FIRE) no longer counts P2: 4 assigned... P2 gone, need rises to 2
    const fire = board.find((g) => g.tag_group_id === FIRE)!;
    expect(groupCount(fire, applyPending(puzzles, board, [{ kind: "feedsNothing", puzzleId: 2, answerId: null, on: true }])).pending).toBe(0);
    const p4 = applyPending(puzzles, board, [{ kind: "feedsNothing", puzzleId: 4, answerId: null, on: true }]).find((p) => p.id === 4)!;
    expect(p4.rounds).toEqual([]);
    expect(p4.answers.every((a) => a.placements.length === 0 && a.feeds_nothing)).toBe(true);
  });
});

describe("tapResult", () => {
  const none: Selection = { kind: "none" };
  const metaTap = (groupId: number) => ({ kind: "meta" as const, groupId, groupCode: NAMES[groupId].toLowerCase() });
  it("answer first: tap a row selects it; tapping a meta places and clears", () => {
    const { puzzles } = setup();
    const row = rowOf(puzzles, "a:7:6"); // PLUM, unassigned
    const sel = tapResult(none, { kind: "row", row }, puzzles);
    expect(sel).toEqual({ sel: { kind: "row", key: "a:7:6" }, ops: [] });
    const done = tapResult(sel.sel, metaTap(FIRE), puzzles);
    expect(done.sel).toEqual(none);
    expect(done.ops).toEqual(opFor(row, { kind: "meta", groupId: FIRE, groupCode: "fire" }, puzzles));
    expect(done.ops).toEqual([placeAdd(7, 6, FIRE)]);
  });
  it("answer first: Feeds nothing and Back to unassigned targets go through opFor", () => {
    const { puzzles } = setup();
    const row = rowOf(puzzles, "a:1:1"); // KIWI placed on FIRE
    const sel: Selection = { kind: "row", key: row.key };
    expect(tapResult(sel, { kind: "target", target: { kind: "unassign" } }, puzzles))
      .toEqual({ sel: none, ops: [{ kind: "clearAnswer", puzzleId: 1, answerId: 1 }] });
    expect(tapResult(sel, { kind: "target", target: { kind: "feedsNothing" } }, puzzles).ops)
      .toEqual([{ kind: "feedsNothing", puzzleId: 1, answerId: 1, on: true }]);
  });
  it("tapping the selected row again cancels; another row moves the selection", () => {
    const { puzzles } = setup();
    const a = rowOf(puzzles, "a:7:6"), b = rowOf(puzzles, "a:4:4");
    const sel: Selection = { kind: "row", key: a.key };
    expect(tapResult(sel, { kind: "row", row: a }, puzzles)).toEqual({ sel: none, ops: [] });
    expect(tapResult(sel, { kind: "row", row: b }, puzzles)).toEqual({ sel: { kind: "row", key: b.key }, ops: [] });
  });
  it("escape cancels any selection", () => {
    const { puzzles } = setup();
    expect(tapResult({ kind: "row", key: "a:7:6" }, { kind: "escape" }, puzzles)).toEqual({ sel: none, ops: [] });
    expect(tapResult({ kind: "fill", groupId: FIRE }, { kind: "escape" }, puzzles)).toEqual({ sel: none, ops: [] });
  });
  it("meta first: enters fill; each row tap yields ops and stays in fill; same meta again ends it", () => {
    const { puzzles } = setup();
    const fill = tapResult(none, metaTap(EARTH), puzzles);
    expect(fill).toEqual({ sel: { kind: "fill", groupId: EARTH }, ops: [] });
    const r1 = tapResult(fill.sel, { kind: "row", row: rowOf(puzzles, "a:7:6") }, puzzles);
    expect(r1.sel).toEqual({ kind: "fill", groupId: EARTH });
    expect(r1.ops).toEqual([placeAdd(7, 6, EARTH)]);
    const r2 = tapResult(r1.sel, { kind: "row", row: rowOf(puzzles, "a:4:4") }, puzzles);
    expect(r2.ops).toEqual([placeAdd(4, 4, EARTH)]);
    expect(r2.sel).toEqual({ kind: "fill", groupId: EARTH });
    expect(tapResult(r2.sel, metaTap(EARTH), puzzles)).toEqual({ sel: none, ops: [] });
  });
  it("meta first: tapping a different meta switches the fill target", () => {
    const { puzzles } = setup();
    expect(tapResult({ kind: "fill", groupId: FIRE }, metaTap(SKY), puzzles))
      .toEqual({ sel: { kind: "fill", groupId: SKY }, ops: [] });
  });
  it("a Feeds nothing / unassign tap with no row selected does nothing", () => {
    const { puzzles } = setup();
    expect(tapResult(none, { kind: "target", target: { kind: "feedsNothing" } }, puzzles)).toEqual({ sel: none, ops: [] });
  });
});

describe("reconcileSelection", () => {
  const keysIn = new Set(["a:7:6"]), metasIn = new Set([FIRE]);
  it("keeps a selection that still exists", () => {
    expect(reconcileSelection({ kind: "row", key: "a:7:6" }, keysIn, metasIn)).toEqual({ kind: "row", key: "a:7:6" });
    expect(reconcileSelection({ kind: "fill", groupId: FIRE }, keysIn, metasIn)).toEqual({ kind: "fill", groupId: FIRE });
  });
  it("a missing row key clears to none", () => {
    expect(reconcileSelection({ kind: "row", key: "a:9:9" }, keysIn, metasIn)).toEqual({ kind: "none" });
  });
  it("a missing fill meta clears to none", () => {
    expect(reconcileSelection({ kind: "fill", groupId: WATER }, keysIn, metasIn)).toEqual({ kind: "none" });
  });
});

describe("overfillFor / overfillPrompt", () => {
  const { board, puzzles } = setup();
  const placeOnly = (g: number): PendingOp => ({ kind: "place", puzzleId: 7, answerId: 6, groupId: g, groupCode: NAMES[g].toLowerCase(), mode: "only" });

  it("asks for PLUM -> EARTH (confirmed 2, already full)", () => {
    const r = overfillFor(board, puzzles, EARTH, placeOnly(EARTH));
    expect(r?.meta.tag_group_id).toBe(EARTH);
    expect(r?.before.need).toBe(-1);
  });
  it("does not ask for PLUM -> FIRE, a guess (WATER) or an unknown count (SKY)", () => {
    expect(overfillFor(board, puzzles, FIRE, placeOnly(FIRE))).toBeNull();
    expect(overfillFor(board, puzzles, WATER, placeOnly(WATER))).toBeNull();
    expect(overfillFor(board, puzzles, SKY, placeOnly(SKY))).toBeNull();
  });
  it("asks for a card move of unsolved P6 onto EARTH", () => {
    const op: PendingOp = { kind: "retag", puzzleId: 6, groupId: EARTH, groupCode: "earth", mode: "move" };
    expect(overfillFor(board, puzzles, EARTH, op)).not.toBeNull();
  });
  it("asks for a card move/add of SOLVED PLUM (P7) onto EARTH, and for an excluded solved card", () => {
    for (const mode of ["move", "add"] as const) {
      const op: PendingOp = { kind: "retag", puzzleId: 7, groupId: EARTH, groupCode: "earth", mode };
      expect(overfillFor(board, puzzles, EARTH, op)?.before.need).toBe(-1);
    }
    expect(overfillFor(board, puzzles, FIRE, { kind: "retag", puzzleId: 7, groupId: FIRE, groupCode: "fire", mode: "move" })).toBeNull();
  });
  it("a second tap after marking an unsolved puzzle feeds-nothing sees the freed need (no false prompt)", () => {
    const g = board.find((x) => x.tag_group_id === FIRE)!;
    const nothing = applyPending(puzzles, board, [{ kind: "feedsNothing", puzzleId: 2, answerId: null, on: true }]);
    expect(groupCount(g, nothing).need).toBe(2);
  });
  it("formats the shared prompt", () => {
    const r = overfillFor(board, puzzles, EARTH, placeOnly(EARTH))!;
    expect(overfillPrompt(r.meta, r.before, "PLUM")).toEqual({
      title: "Over the expected count",
      message: "Earth expects 2 answers and already has 3. Place PLUM there anyway?",
      confirmLabel: "Place anyway",
    });
  });
});

describe("removes take only the feeds edge (review M1)", () => {
  const FIRE_T = { kind: "meta" as const, groupId: FIRE, groupCode: "fire" };
  const boardRow = (puzzles: Puzzle[], board: ReturnType<typeof fixtureBoard>, key: string): MatchRow => {
    const r = buildRows(puzzles, { filter: { kind: "all" }, find: "", sort: { col: "puzzle", dir: "asc" }, board });
    return [...r.answers, ...r.unsolved].find((x) => x.key === key)!;
  };
  const roundsOf = (puzzles: Puzzle[], id: number) =>
    puzzles.find((p) => p.id === id)!.rounds.map((r) => ({ id: r.id, edges: [...r.edges].sort() }));

  it("every retag remove is sent as edge feeds; add too; move is left to the group's default", () => {
    const op = (mode: "add" | "move" | "remove"): Extract<PendingOp, { kind: "retag" }> =>
      ({ kind: "retag", puzzleId: 6, groupId: FIRE, groupCode: "fire", mode });
    expect(retagParams(op("remove"))).toEqual({ puzzleId: 6, metaCode: "fire", mode: "remove", edge: "feeds" });
    expect(retagParams(op("add"))).toEqual({ puzzleId: 6, metaCode: "fire", mode: "add", edge: "feeds" });
    expect(retagParams(op("move"))).toEqual({ puzzleId: 6, metaCode: "fire", mode: "move" });
  });

  it("A: Undo of placing an answer whose puzzle only informs FIRE keeps the informs tag", () => {
    const { puzzles, board } = edgeShapesFixture();
    const row = boardRow(puzzles, board, "a:20:20");
    expect(row.state).toBe("unassigned");
    const after = applyPending(puzzles, board, opFor(row, FIRE_T, puzzles));
    expect(roundsOf(after, 20)).toEqual([{ id: FIRE, edges: ["feeds", "informs"] }]);
    const inv = inverseOps(row, puzzles, after, board)!;
    expect(inv).toEqual([
      { kind: "clearAnswer", puzzleId: 20, answerId: 20 },
      { kind: "retag", puzzleId: 20, groupId: FIRE, groupCode: "fire", mode: "remove" },
    ]);
    const back = applyPending(after, board, inv);
    expect(roundsOf(back, 20)).toEqual([{ id: FIRE, edges: ["informs"] }]);
    expect(back.find((p) => p.id === 20)!.answers[0].placements).toEqual([]);
  });

  it("B: Undo of tagging an unassigned puzzle onto FIRE removes FIRE only, not its targetless group", () => {
    const { puzzles, board } = edgeShapesFixture();
    const row = boardRow(puzzles, board, "p:21");
    expect(row).toMatchObject({ state: "assigned", metaIds: [], groupIds: [HOLD] }); // in a plain group
    const after = applyPending(puzzles, board, opFor(row, FIRE_T, puzzles));
    expect(roundsOf(after, 21)).toEqual([{ id: HOLD, edges: ["feeds"] }, { id: FIRE, edges: ["feeds"] }]);
    const inv = inverseOps(row, puzzles, after, board);
    expect(inv).toEqual([{ kind: "retag", puzzleId: 21, groupId: FIRE, groupCode: "fire", mode: "remove" }]);
    expect(roundsOf(applyPending(after, board, inv!), 21)).toEqual([{ id: HOLD, edges: ["feeds"] }]);
  });

  it("C: Back to unassigned on a row that feeds and informs FIRE keeps the informs tag", () => {
    const { puzzles, board } = edgeShapesFixture();
    const row = boardRow(puzzles, board, "p:22");
    const ops = opFor(row, { kind: "unassign" }, puzzles);
    expect(ops).toEqual([{ kind: "retag", puzzleId: 22, groupId: FIRE, groupCode: "fire", mode: "remove" }]);
    expect(roundsOf(applyPending(puzzles, board, ops), 22)).toEqual([{ id: FIRE, edges: ["informs"] }]);
  });
});


describe("removing a row from a meta it is on (red, asked first; user 2026-12-09)", () => {
  it("an answer is unplaced from that meta, and its puzzle leaves once none of its answers is there", () => {
    const { board, puzzles } = setup();
    const row = rowOf(puzzles, "a:1:1");
    const meta = row.metaIds[0];
    expect(isOnMeta(row, meta)).toBe(true);
    const ops = removeOps(row, meta, NAMES[meta].toLowerCase());
    expect(ops).toEqual([{ kind: "place", puzzleId: 1, answerId: 1, groupId: meta, groupCode: NAMES[meta].toLowerCase(), mode: "remove" }]);
    const after = applyPending(puzzles, board, ops);
    expect(rowOf(after, "a:1:1").metaIds).not.toContain(meta);
    const p1 = after.find((p) => p.id === 1)!;
    expect(p1.answers.some((a) => a.placements.includes(meta))).toBe(false);
    expect(p1.rounds.some((r) => r.id === meta && r.edges.includes("feeds"))).toBe(false);
  });
  it("another answer of the puzzle still on that meta keeps the puzzle there", () => {
    const { board, puzzles } = setup();
    const both = structuredClone(puzzles);
    const p4 = both.find((p) => p.id === 4)!;
    for (const a of p4.answers) a.placements = [FIRE];
    const ops = removeOps(rowOf(both, `a:4:${p4.answers[0].id}`), FIRE, "fire");
    const after = applyPending(both, board, ops).find((p) => p.id === 4)!;
    expect(after.answers[0].placements).toEqual([]);
    expect(after.answers[1].placements).toEqual([FIRE]);
    expect(after.rounds.some((r) => r.id === FIRE && r.edges.includes("feeds"))).toBe(true);
  });
  it("an unsolved puzzle loses its feeds tag on that meta", () => {
    const { board, puzzles } = setup();
    const row = rowOf(puzzles, "p:2");
    const ops = removeOps(row, FIRE, "fire");
    expect(ops).toEqual([{ kind: "retag", puzzleId: 2, groupId: FIRE, groupCode: "fire", mode: "remove" }]);
    expect(rowOf(applyPending(puzzles, board, ops), "p:2").metaIds).toEqual([]);
  });
  it("a meta the row is not on: nothing to remove", () => {
    const { puzzles } = setup();
    const row = rowOf(puzzles, "p:2");
    expect(isOnMeta(row, WATER)).toBe(false);
    expect(removeOps(row, WATER, "water")).toEqual([]);
  });
});


// ---- minis (mirrors tests/test_matching.py, same numbers) ----

const mini = (id: number, o: Partial<Puzzle> = {}): MiniPuzzle => ({ ...mk(id, `m${id}`, o), image_media_ids: [] });
/** A mini that is done: one answer in, solved. */
const solvedMini = (id: number, o: Partial<Puzzle> = {}) => mini(id, { solved: true, answers: [ans(id, `A${id}`)], ...o });
const target = (minis: MiniPuzzle[], groupId = FIRE, id = 100): Puzzle =>
  mk(id, "T", { is_meta: true, is_minimeta: minis.length > 0, mini_puzzles: minis, rounds: [rd(groupId, ["target"], true)] });
/** A solved feeder with its answer placed on the group. */
const feederY = (o: Partial<Puzzle> = {}, groupId = FIRE) =>
  mk(200, "Y", { solved: true, answers: [ans(900, "Y", [groupId])], rounds: [rd(groupId, ["feeds"])], ...o });
const groupOf = (puzzles: Puzzle[], o: Partial<BoardGroup> = {}, groupId = FIRE, targetId = 100): BoardGroup => ({
  ...fixtureBoard()[0], tag_group_id: groupId, target_puzzle_id: targetId, puzzles,
  expected_feeding_answers: null, expected_feeding_answers_confirmed: true, ...o,
});
const five = (extra: Partial<Puzzle>[] = []) => [1, 2, 3, 4, 5].map((i) => mini(i, extra[i - 1] ?? {}));
const nums = (g: BoardGroup, ps: Puzzle[]) => {
  const c = groupCount(g, ps);
  return [c.assigned, c.pending, c.expected, c.need];
};

describe("headerProgress", () => {
  // Three feeders tagged; two solved, one of them with two answers here: 3 answers, 2 feeders.
  const two = mk(201, "Z", { solved: true, expected_answers: 2,
    answers: [ans(901, "Z1", [FIRE]), ans(902, "Z2", [FIRE])], rounds: [rd(FIRE, ["feeds"])] });
  const open = mk(202, "O", { rounds: [rd(FIRE, ["feeds"])] });
  const g = (o: Partial<BoardGroup> = {}) =>
    groupOf([target([]), feederY(), two, open], { num_feeders: 3, num_solved_feeders: 2, ...o });

  it("counts answers in against Expect", () => {
    expect(headerProgress(g({ expected_feeding_answers: 10 }))).toEqual({ count: "3/10", noun: "answers" });
  });
  it("marks a guessed Expect", () => {
    expect(headerProgress(g({ expected_feeding_answers: 10, expected_feeding_answers_confirmed: false })).count).toBe("3/10?");
  });
  it("counts tagged feeders while Expect is unknown", () => {
    expect(headerProgress(g())).toEqual({ count: "2/3", noun: "feeders solved" });
  });
  it("keeps counting answers once the meta is solved", () => {
    expect(headerProgress(g({ expected_feeding_answers: 10, target_solved: true })).count).toBe("3/10");
  });
  it("uses the worked-out Expect of a target with minis", () => {
    const ps = [target([solvedMini(1), mini(2)]), feederY()];
    expect(headerProgress(groupOf(ps, { num_feeders: 1, num_solved_feeders: 1 }))).toEqual({ count: "2/3", noun: "answers" });
  });
  it("ignores a leftover Expect on a group that takes none", () => {
    expect(headerProgress(g({ expected_feeding_answers: 10, group_type: "Runaround" })).noun).toBe("feeders solved");
    expect(headerProgress(g({ expected_feeding_answers: 10, target_puzzle_id: 0 })).noun).toBe("feeders solved");
  });
});

describe("groupCount with minis", () => {
  it("no minis, nothing stored: Expect stays unknown", () => {
    const ps = [target([]), feederY()];
    expect(nums(groupOf(ps), ps)).toEqual([1, 0, null, null]);
    expect(effectiveExpected(groupOf(ps), ps)).toEqual({ expected: null, confirmed: true });
  });
  it("example C: 5 minis, 3 solved, Y solved and placed", () => {
    const ps = [target([solvedMini(1), solvedMini(2), solvedMini(3), mini(4), mini(5)]), feederY()];
    expect(nums(groupOf(ps), ps)).toEqual([4, 2, 6, 0]);
  });
  it("one mini expecting 2 makes the total 6", () => {
    const ps = [target(five([{ expected_answers: 2 }]))];
    expect(effectiveExpected(groupOf(ps), ps).expected).toBe(6);
    expect(miniTotal(groupOf(ps), ps)).toBe(6);
  });
  it("a feeder that expects 1 adds to Expect but not to the minis' total", () => {
    const ps = [target(five([{ expected_answers: 2 }])), feederY({ solved: false, answers: [] })];
    expect(effectiveExpected(groupOf(ps), ps).expected).toBe(7);
    expect(miniTotal(groupOf(ps), ps)).toBe(6);
  });
  it("a guessed mini makes Expect a guess; all confirmed, not", () => {
    const guessed = [target(five([{}, { expected_answers_confirmed: false }]))];
    expect(effectiveExpected(groupOf(guessed), guessed).confirmed).toBe(false);
    const sure = [target(five())];
    expect(effectiveExpected(groupOf(sure), sure).confirmed).toBe(true);
  });
  it("a guessed feeder makes Expect a guess", () => {
    const ps = [target([mini(1), mini(2)]), feederY({ solved: false, answers: [], expected_answers_confirmed: false })];
    expect(effectiveExpected(groupOf(ps), ps).confirmed).toBe(false);
  });
  it("a hand-set Expect wins, with its own confirmation", () => {
    const ps = [target(five())];
    expect(nums(groupOf(ps, { expected_feeding_answers: 8 }), ps)).toEqual([0, 5, 8, 3]);
    expect(effectiveExpected(groupOf(ps, { expected_feeding_answers: 8, expected_feeding_answers_confirmed: false }), ps))
      .toEqual({ expected: 8, confirmed: false });
  });
  it("a mini expecting 3 with 1 answer in, unsolved: its other 2 are pending", () => {
    const ps = [target([mini(1, { expected_answers: 3, answers: [ans(1, "A")] })])];
    expect(nums(groupOf(ps), ps)).toEqual([1, 2, 3, 0]);
  });
  it("two minis, one expecting 1 with none in, one expecting 3 with 1 in: Expect 4, Assigned 1, pending 3", () => {
    const ps = [target([mini(1), mini(2, { expected_answers: 3, answers: [ans(2, "A")] })])];
    expect(nums(groupOf(ps), ps)).toEqual([1, 3, 4, 0]);
  });
  it("a solved mini expecting 3 with 1 answer owes nothing", () => {
    const ps = [target([mini(1, { solved: true, expected_answers: 3, answers: [ans(1, "A")] })])];
    const c = groupCount(groupOf(ps), ps);
    expect([c.assigned, c.pending]).toEqual([1, 0]);
  });
  it("minis count only in the group their parent is the target of", () => {
    const px = target([solvedMini(1), mini(2)], FIRE, 100);
    const po = target([solvedMini(3), solvedMini(4), solvedMini(5)], WATER, 101);
    const ps = [px, po];
    const gx = groupOf(ps, {}, FIRE, 100), go = groupOf(ps, {}, WATER, 101);
    expect(nums(gx, ps)).toEqual([1, 1, 2, 0]);
    expect(nums(go, ps)).toEqual([3, 0, 3, 0]);
    expect(miniTotal(gx, ps)).toBe(2);
  });
});

describe("the Expect editor's rules", () => {
  const ps = [target(five([{ expected_answers: 2 }]))]; // minis' total 6
  it("the minimum is the minis' total, 0 with none", () => {
    expect(expectMinimum(groupOf(ps), ps)).toBe(6);
    expect(expectMinimum(groupOf([target([])]), [target([])])).toBe(0);
  });
  it("a number below the minimum is refused with the server's sentence", () => {
    expect(checkExpectedInput(groupOf(ps), ps, "5")).toEqual({
      ok: false, message: "It can't be set below the 6 answers its minis give.",
    });
    expect(checkExpectedInput(groupOf(ps), ps, "5?").ok).toBe(false);
  });
  it("the minimum itself and above are accepted, guess mark kept", () => {
    expect(checkExpectedInput(groupOf(ps), ps, "6")).toEqual({ ok: true, count: 6, guess: false });
    expect(checkExpectedInput(groupOf(ps), ps, "8?")).toEqual({ ok: true, count: 8, guess: true });
  });
  it("clearing is allowed (back to the worked-out number); junk is refused", () => {
    expect(checkExpectedInput(groupOf(ps), ps, " ")).toEqual({ ok: true, count: null, guess: false });
    const junk = checkExpectedInput(groupOf(ps), ps, "x");
    expect(junk.ok).toBe(false);
  });
  it("with nothing stored the editor starts from the worked-out number", () => {
    expect(formatExpected(groupCount(groupOf(ps), ps))).toBe("6");
    const guessed = [target(five([{ expected_answers_confirmed: false }]))];
    expect(formatExpected(groupCount(groupOf(guessed), guessed))).toBe("5?");
  });
});

describe("memberBadge", () => {
  it("unpromoted: solved minis over all minis", () => {
    const p = target([solvedMini(1), solvedMini(2), solvedMini(3), mini(4), mini(5)]);
    expect(memberBadge(p, null, [p])).toEqual({ solved: 3, total: 5, feeders: 0 });
  });
  it("promoted (example C): minis plus the group's feeders, Y solved", () => {
    const p = target([solvedMini(1), solvedMini(2), solvedMini(3), mini(4), mini(5)]);
    const ps = [p, feederY()];
    expect(memberBadge(p, groupOf(ps), ps)).toEqual({ solved: 4, total: 6, feeders: 1 });
  });
  it("a feeder of another group is not counted", () => {
    const p = target([mini(1)]);
    const ps = [p, feederY({}, WATER)];
    expect(memberBadge(p, groupOf(ps), ps)).toEqual({ solved: 0, total: 1, feeders: 0 });
  });
});

describe("expectEditAction: an unchanged value never saves", () => {
  const ps = [target(five())]; // nothing stored: shows the worked-out 5
  it("unchanged text, nothing stored: no save", () => expect(expectEditAction(groupOf(ps), ps, "5")).toBe("none"));
  it("unchanged text (whitespace aside), a stored value: no save", () => {
    const g = groupOf(ps, { expected_feeding_answers: 8 });
    expect(expectEditAction(g, ps, "8")).toBe("none");
    expect(expectEditAction(g, ps, " 8 ")).toBe("none");
  });
  it("an unchanged guess: no save", () => {
    const g = groupOf(ps, { expected_feeding_answers: 8, expected_feeding_answers_confirmed: false });
    expect(expectEditAction(g, ps, "8?")).toBe("none");
  });
  it("changed text saves, with or without a stored value", () => {
    expect(expectEditAction(groupOf(ps), ps, "7")).toBe("save");
    expect(expectEditAction(groupOf(ps, { expected_feeding_answers: 8 }), ps, "9")).toBe("save");
    expect(expectEditAction(groupOf(ps, { expected_feeding_answers: 8 }), ps, "8?")).toBe("save");
  });
  it("cleared text saves as a clear when something is stored, else nothing", () => {
    expect(expectEditAction(groupOf(ps, { expected_feeding_answers: 8 }), ps, "")).toBe("save");
    expect(expectEditAction(groupOf(ps), ps, "")).toBe("none");
  });
});

describe("miniBadges: per-puzzle numbers, only for puzzles with minis", () => {
  it("has an entry only for a puzzle with minis, with its group's feeders when promoted", () => {
    const p = target([solvedMini(1), mini(2)]);
    const y = feederY();
    const plain = mk(300, "Plain");
    const board = [groupOf([p, y, plain])];
    const m = miniBadges(board);
    expect([...m.keys()]).toEqual([100]);
    expect(m.get(100)).toEqual({ solved: 2, total: 3, feeders: 1 });
  });
  it("a new board array gives equal numbers (rows get primitives, so their props hold still)", () => {
    const p = target([solvedMini(1), mini(2)]);
    const a = miniBadges([groupOf([p])]);
    const b = miniBadges([groupOf([p])]);
    expect(b.get(100)).toEqual(a.get(100));
    expect(miniBadges([groupOf([mk(300, "Plain")], {}, FIRE, 300)]).size).toBe(0);
  });
});

// An unassigned row's tap and "Also feeds…" did the same thing (user, 2026-12-15): the
// menu only appears once a row is on a meta, and the hint says "move" only then.
describe("rows not yet on a meta", () => {
  it("only a row already on a meta offers Also feeds", () => {
    const { puzzles } = setup();
    expect(canAlsoFeed(rowOf(puzzles, "p:2"))).toBe(true); // on Fire
    expect(canAlsoFeed(rowOf(puzzles, "p:6"))).toBe(false); // unassigned
  });
  it("the hint moves an assigned row and puts an unassigned one on a meta", () => {
    const { puzzles } = setup();
    expect(selectionHint(rowOf(puzzles, "p:2"), "P2")).toBe("Now tap a meta to move P2 there");
    expect(selectionHint(rowOf(puzzles, "p:6"), "P6")).toBe("Now tap a meta to put P6 on it");
  });
});

describe("the matching panel's Puzzle column", () => {
  it("files a name under the word after a leading The, A or An", () => {
    const puzzles = [mk(1, "Wyvern"), mk(2, "The Withered Lover"), mk(3, "Wheel"), mk(4, "A Torso")];
    const r = buildRows(puzzles, { filter: { kind: "all" }, find: "", sort: { col: "puzzle", dir: "asc" } });
    expect(r.unsolved.map((x) => x.puzzleName)).toEqual(["A Torso", "Wheel", "The Withered Lover", "Wyvern"]);
  });
});

describe("givenCount (mirrors tests/test_given_matching.py)", () => {
  const given = (): GivenAnswer[] =>
    ([["ARIEL", [11]], ["BAKER", [11, 12]], ["CAROL", [12]], ["DELTA", []]] as [string, number[]][])
      .map(([answer, placed_on], i) => ({ id: i + 1, answer, position: i + 1, feeds_nothing: false, placed_on }));
  const mini = (id: number, o: Partial<MiniPuzzle> = {}) => ({ ...mk(id, `M${id}`), image_media_ids: [], ...o }) as MiniPuzzle;

  it("counts only this mini's placements", () => {
    expect(givenCount(mini(11, { given_expected: 3, given_expected_confirmed: true }), given()))
      .toEqual({ groupId: 11, assigned: 2, pending: 0, expected: 3, confirmed: true, need: 1 });
    expect(givenCount(mini(12, { given_expected: null, given_expected_confirmed: true }), given()))
      .toEqual({ groupId: 12, assigned: 2, pending: 0, expected: null, confirmed: true, need: null });
  });
  it("over, and a guess", () => {
    expect(givenCount(mini(11, { given_expected: 1, given_expected_confirmed: false }), given()))
      .toEqual({ groupId: 11, assigned: 2, pending: 0, expected: 1, confirmed: false, need: -1 });
  });
  it("an unset expected count (older server) is unconstrained; no placed_on counts nowhere", () => {
    expect(givenCount(mini(11), given())).toMatchObject({ assigned: 2, expected: null, confirmed: true, need: null });
    const bare = [{ id: 1, answer: "X", position: 1, feeds_nothing: false }];
    expect(givenCount(mini(11), bare).assigned).toBe(0);
  });
});
