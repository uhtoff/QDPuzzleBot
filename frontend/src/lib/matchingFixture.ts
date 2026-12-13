import type { BoardGroup, Puzzle, PuzzleAnswer, PuzzleTagGroup } from "../types";

// ---- the spec's shared fixture (stage 4 design, "Worked examples") ----
export const FIRE = 1, WATER = 2, SKY = 3, EARTH = 4, SUN = 5, HOLD = 6;
export const NAMES: Record<number, string> = { 1: "Fire", 2: "Water", 3: "Sky", 4: "Earth", 5: "Sun", 6: "Hold" };

export const ans = (id: number, answer: string, placements: number[] = [], feeds_nothing = false): PuzzleAnswer => ({
  id, answer, position: id, feeds_nothing, placements,
});
export const rd = (id: number, edges: string[], is_target_of = false): PuzzleTagGroup => ({
  id, name: NAMES[id], group_code: NAMES[id].toLowerCase(), is_target_of, edges, group_type: "Metapuzzle",
});
export const mk = (id: number, name: string, o: Partial<Puzzle> = {}): Puzzle => ({
  id, name, url: null, channel_id: null, discord_url: null, discord_deep_url: null, sheet_url: null,
  is_meta: false, meta_kind: null, is_minimeta: false, feeds_nothing: false, status: null, solved: false,
  on_solved_sheet: false, solution: null, answers: [], expected_answers: 1, expected_answers_confirmed: true,
  priority: null, puzzle_type: null, notes: [], start_time: null, solve_time: null, last_activity: null,
  activity: null, rounds: [], sheets: [], mini_puzzles: [], voice_channel_id: null, voice_url: null,
  voice_count: 0, presence_count: 0, ...o,
});

export function fixturePuzzles(): Puzzle[] {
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
    mk(9, "P9", { feeds_nothing: true }),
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

export function fixtureBoard(puzzles: Puzzle[] = fixturePuzzles()): BoardGroup[] {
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

/** Review M1's edge shapes, on top of the spec fixture (which they would otherwise skew):
 *  P20 is solved with an unassigned answer and only an `informs` tag on FIRE; P21 is unsolved
 *  with a `feeds` tag on HOLD, a group with no target, so its row is unassigned; P22 is
 *  unsolved and both feeds and informs FIRE. */
export function edgeShapesFixture(): { puzzles: Puzzle[]; board: BoardGroup[] } {
  const puzzles = [
    ...fixturePuzzles(),
    mk(20, "P20", { solved: true, answers: [ans(20, "APPLE")], rounds: [rd(FIRE, ["informs"])] }),
    mk(21, "P21", { rounds: [rd(HOLD, ["feeds"])] }),
    mk(22, "P22", { rounds: [rd(FIRE, ["feeds", "informs"])] }),
  ];
  const board = fixtureBoard(puzzles);
  const fire = board.find((g) => g.tag_group_id === FIRE)!;
  board.push({
    ...fire, tag_group_id: HOLD, name: NAMES[HOLD], group_code: NAMES[HOLD].toLowerCase(),
    group_type: "Group", target_puzzle_id: 0, expected_feeding_answers: null,
    puzzles: puzzles.filter((p) => p.rounds.some((r) => r.id === HOLD)),
  });
  return { puzzles, board };
}

/** Meta kind with a self-feeding target and mixed feeders (S2/M6). Mirrored in
 *  tests/test_matching.py _kind_fixture(); keep the two in step. A group is a
 *  metameta only when EVERY feeds member other than its own target is a target.
 *  FIRE: target self-feeds, nothing else. WATER: an ordinary feeder plus one
 *  sub-meta. SKY: a plain meta. SUN: only sub-metas. EARTH: self-feeds plus one
 *  sub-meta. HOLD: Capstone-typed, target self-feeds. */
export function metaKindFixture(): { puzzles: Puzzle[]; board: BoardGroup[] } {
  const r = (id: number, edges: string[], is_target_of = false, group_type = "Metapuzzle"): PuzzleTagGroup =>
    ({ ...rd(id, edges, is_target_of), group_type });
  const puzzles = [
    mk(100, "P100", { is_meta: true, rounds: [r(FIRE, ["feeds"], true), r(EARTH, ["feeds"])] }),
    mk(101, "P101", { is_meta: true, rounds: [r(SKY, ["target"], true), r(WATER, ["feeds"]), r(SUN, ["feeds"])] }),
    mk(102, "P102", { is_meta: true, rounds: [r(WATER, ["target"], true), r(SUN, ["feeds"])] }),
    mk(103, "P103", { is_meta: true, rounds: [r(SUN, ["target"], true)] }),
    mk(104, "P104", { is_meta: true, rounds: [r(EARTH, ["feeds"], true)] }),
    mk(105, "P105", { is_meta: true, rounds: [r(HOLD, ["feeds"], true, "Capstone")] }),
    mk(1, "P1", { rounds: [r(WATER, ["feeds"])] }),
    mk(2, "P2", { rounds: [r(SKY, ["feeds"])] }),
  ];
  const grp = (id: number, target: number, group_type = "Metapuzzle"): BoardGroup => ({
    tag_group_id: id, name: NAMES[id], group_code: NAMES[id].toLowerCase(), bucket: null,
    puzzles: puzzles.filter((p) => p.rounds.some((x) => x.id === id)),
    target_solution: null, target_solved: false, num_feeders: 0, num_solved_feeders: 0,
    rollup_stale: false, rollup_error: null, source_mode: "round", group_type,
    target_puzzle_id: target, expected_feeding_answers: null, expected_feeding_answers_confirmed: true,
  });
  const board = [
    grp(FIRE, 100), grp(WATER, 102), grp(SKY, 101), grp(SUN, 103), grp(EARTH, 104), grp(HOLD, 105, "Capstone"),
  ];
  return { puzzles, board };
}
