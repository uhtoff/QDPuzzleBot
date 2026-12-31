import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import {
  ApiError, addGivenOptions, editGivenOptions, deleteRoundBody, fetchHuntBoard, friendlyError, givenErrorToasts, withSolveApplied,
  givenFeedsNothingOptions, givenWritesInFlight, placeGivenOptions, rebuildGivenMatchingOptions, setGivenExpectedOptions, withGivenState,
  reconcilePath,
} from "./api";
import { notifyError } from "./util";

vi.mock("./util", async (orig) => ({ ...(await orig<typeof import("./util")>()), notifyError: vi.fn() }));

describe("friendlyError sheet-mode slugs", () => {
  it("explains each sheet-mode refusal in plain English", () => {
    expect(friendlyError({ error: "sheet_mode_locked" }, 409)).toBe(
      "This hunt already has puzzles or groups, so its sheet mode can't be changed.",
    );
    // Reworded with the third mode (sheet engine stage 6): a groups hunt is
    // refused a solved spreadsheet too, and there are three modes to name.
    expect(friendlyError({ error: "files_mode_no_solved_sheet" }, 409)).toBe(
      "A solved spreadsheet can only be turned on while the hunt's sheet mode is tabs.",
    );
    expect(friendlyError({ error: "bad_sheet_mode" }, 400)).toMatch(/tabs, files or groups/);
    expect(friendlyError({ error: "sheet_mode_failed" }, 502)).toMatch(/sheet mode/);
  });

  it("still falls back to the raw slug for an unknown error", () => {
    expect(friendlyError({ error: "something_new" }, 500)).toBe("something_new");
  });
});

describe("reconcilePath", () => {
  it("leaves the request as it always was when both halves are run", () => {
    expect(reconcilePath("U1", "report", "all")).toBe("/api/hunts/U1/reconcile?mode=report");
    expect(reconcilePath("U1", "apply-orphans", "all")).toBe("/api/hunts/U1/reconcile?mode=apply-orphans");
  });

  it("names the half beside the mode when only one is run", () => {
    expect(reconcilePath("U1", "apply", "discord")).toBe("/api/hunts/U1/reconcile?mode=apply&part=discord");
    expect(reconcilePath("U1", "apply-orphans", "sheets")).toBe(
      "/api/hunts/U1/reconcile?mode=apply-orphans&part=sheets");
  });
});

describe("friendlyError mini refusals", () => {
  it("words each refusal", () => {
    expect(friendlyError({ error: "mini_no_tags", message: "x" }, 409)).toBe(
      "A mini can't be tagged into a group.");
    expect(friendlyError({ error: "mini_of_a_mini", message: "x" }, 409)).toBe(
      "A mini can't have minis of its own.");
  });
});

describe("friendlyError bad_destination", () => {
  it("shows the server's reason, with a fallback", () => {
    const msg = "Plum is in Fern's own Discord category, and a fold deletes that category.";
    expect(friendlyError({ error: "bad_destination", message: msg }, 400)).toBe(msg);
    expect(friendlyError({ error: "bad_destination" }, 400)).toMatch(/no Discord category/);
  });
});

describe("friendlyError teams_still_playing", () => {
  it("shows the server's message, with a fallback", () => {
    const msg = "2 team(s) are still playing **Big Hunt** — archive their servers to the hub first.";
    expect(friendlyError({ error: "teams_still_playing", message: msg }, 409)).toBe(msg);
    expect(friendlyError({ error: "teams_still_playing" }, 409)).toMatch(/archive their servers/);
  });
});

describe("friendlyError copy-emoji refusals", () => {
  it("says each one in plain words, never the slug", () => {
    for (const slug of ["not_linked_to_hub", "no_bot_channel", "already_copying", "bot_unavailable"]) {
      expect(friendlyError({ error: slug }, 409)).not.toBe(slug);
    }
    expect(friendlyError({ error: "not_linked_to_hub" }, 409)).toMatch(/isn't linked to a hub/);
    expect(friendlyError({ error: "no_bot_channel" }, 409)).toMatch(/#bot-commands/);
  });

  it("shows the server's own message for a copy already running and a hub it can't find", () => {
    const running = "Emoji are already being copied to this server; wait for that to finish.";
    expect(friendlyError({ error: "already_copying", message: running }, 409)).toBe(running);
    const hub = "The bot can't find the hub for Big Hunt: its hub role has been deleted, or the bot is no longer on the hub.";
    expect(friendlyError({ error: "hub_unavailable", message: hub }, 503)).toBe(hub);
  });
});

describe("friendlyError voice slugs", () => {
  it("explains each create-voice refusal", () => {
    expect(friendlyError({ error: "solved" }, 409)).toBe("This puzzle is solved — no new voice channel.");
    expect(friendlyError({ error: "no_hunt_category" }, 409)).toBe(
      "Can't find the hunt's category to copy permissions from.",
    );
    expect(friendlyError({ error: "archived" }, 409)).toMatch(/archived/);
  });
});

describe("friendlyError placement slugs", () => {
  it("has copy for the placement slugs", () => {
    for (const slug of ["no_target", "not_placed", "mini_answer", "cannot_on_meta"]) {
      expect(friendlyError({ error: slug }, 400)).not.toBe(slug);
    }
  });
  it("gives a placement refused for a mini its own text, not the voice one", () => {
    expect(friendlyError({ error: "mini_answer" }, 400)).toBe(
      "A mini-puzzle's answers feed its minimeta.",
    );
    expect(friendlyError({ error: "mini" }, 409)).toBe(
      "Minis share their minimeta's voice channel.",
    );
  });
});

describe("friendlyError answers slugs", () => {
  it("names the shortfall for answers_short", () => {
    expect(friendlyError({ error: "answers_short", have: 2, expected: 3 }, 409)).toBe(
      "This puzzle is expecting 3 answers and this would only be the 2nd.",
    );
  });
  it("names the limit for answer_too_long", () => {
    expect(friendlyError({ error: "answer_too_long", max: 250 }, 400)).toBe(
      "That answer is too long — an answer can be at most 250 characters.",
    );
  });
  it("names the item when answer_too_long carries one", () => {
    expect(friendlyError({ error: "answer_too_long", max: 250, item: "XXXXXXXXXXXXXXXXXXXX\u2026" }, 400)).toBe(
      '"XXXXXXXXXXXXXXXXXXXX\u2026" is longer than 250 characters.',
    );
  });
  it("has copy for the other answer slugs", () => {
    for (const slug of ["bad_count", "bad_answer", "answer_not_found", "change_needs_one",
                        "answer_too_long"]) {
      expect(friendlyError({ error: slug }, 400)).not.toBe(slug);
    }
  });
});

describe("friendlyError make-target slugs", () => {
  it("explains a target that changed while the user was choosing", () => {
    expect(friendlyError({ error: "target_changed" }, 409)).toBe(
      "This group's target changed while you were choosing — nothing was changed. Refresh and try again.");
  });
});

describe("deleteRoundBody", () => {
  it("sends the target the dialog showed, and null for none", () => {
    expect(deleteRoundBody({ target_puzzle_id: 42 }, true)).toEqual(
      { keep_puzzles: true, expected_target_id: 42 });
    expect(deleteRoundBody({ target_puzzle_id: 0 }, false)).toEqual(
      { keep_puzzles: false, expected_target_id: null });
    expect(deleteRoundBody({ target_puzzle_id: null }, true).expected_target_id).toBeNull();
  });
});

describe("withSolveApplied", () => {
  const board = () => [{
    tag_group_id: 1,
    puzzles: [
      { id: 10, solved: false, solution: null, status: "in progress",
        mini_puzzles: [
          { id: 11, solved: false, solution: null, status: "unstarted" },
          { id: 12, solved: false, solution: null, status: "stuck" },
        ] },
      { id: 20, solved: false, solution: null, status: "unstarted", mini_puzzles: [] },
    ],
  }];

  it("solves a child under its parent and leaves its sibling and parent alone", () => {
    const [g] = withSolveApplied(board(), 12, "HOPE", "full");
    const parent = g.puzzles[0];
    expect(parent.mini_puzzles?.[1]).toMatchObject({ id: 12, solved: true, solution: "HOPE", status: "solved" });
    expect(parent.mini_puzzles?.[0]).toMatchObject({ id: 11, solved: false, solution: null, status: "unstarted" });
    expect(parent).toMatchObject({ id: 10, solved: false, solution: null, status: "in progress" });
    expect(g.puzzles[1]).toMatchObject({ id: 20, solved: false });
  });

  it("solves a top-level puzzle and leaves its children alone", () => {
    const [g] = withSolveApplied(board(), 10, "RUIN", "full");
    expect(g.puzzles[0]).toMatchObject({ id: 10, solved: true, solution: "RUIN", status: "solved" });
    expect(g.puzzles[0].mini_puzzles?.map((m) => m.solved)).toEqual([false, false]);
  });

  it("a backsolve shows as solved at once, with the backsolved status", () => {
    const [g] = withSolveApplied(board(), 20, "RUIN", "full", true);
    expect(g.puzzles[1]).toMatchObject({ id: 20, solved: true, solution: "RUIN", status: "backsolved" });
    // The tick means nothing to an added or partial answer.
    const [h] = withSolveApplied(board(), 20, "RU", "partial", true);
    expect(h.puzzles[1]).toMatchObject({ solved: false, status: "unstarted" });
  });

  it("a partial answer shows the text without marking the child solved", () => {
    const [g] = withSolveApplied(board(), 11, "RU", "partial");
    expect(g.puzzles[0].mini_puzzles?.[0]).toMatchObject({ solved: false, solution: "RU", status: "unstarted" });
  });
});

describe("friendlyError given-answer slugs", () => {
  it("words each refusal, using max when sent", () => {
    expect(friendlyError({ error: "too_many_given", max: 200 }, 400)).toMatch(/at most 200/);
    expect(friendlyError({ error: "given_on_mini" }, 400)).toMatch(/mini/);
    for (const e of ["given_duplicates", "given_duplicate", "given_not_found", "bad_given"]) {
      expect(friendlyError({ error: e }, 400)).not.toBe(e);
    }
  });
});

describe("givenErrorToasts", () => {
  it("is quiet for the two repeats the section re-asks about", () => {
    expect(givenErrorToasts(new ApiError("x", "given_duplicates", 409))).toBe(false);
    expect(givenErrorToasts(new ApiError("x", "given_duplicate", 409))).toBe(false);
  });
  it("toasts every other failure", () => {
    expect(givenErrorToasts(new ApiError("x", "given_not_found", 404))).toBe(true);
    expect(givenErrorToasts(new ApiError("x", "answer_too_long", 400))).toBe(true);
    expect(givenErrorToasts(new ApiError("x", "too_many_given", 400))).toBe(true);
    expect(givenErrorToasts(new TypeError("Failed to fetch"))).toBe(true);
  });
});

describe("given-answer optimistic writes keep where each answer is placed", () => {
  const seed = () => {
    const qc = new QueryClient();
    const given = [
      { id: 1, answer: "ARIEL", position: 1, feeds_nothing: false, placed_on: [11] },
      { id: 2, answer: "BAKER", position: 2, feeds_nothing: false, placed_on: [] as number[] },
    ];
    qc.setQueryData(["hunt", "u"], { board: [{ puzzles: [{ id: 5, given_answers: given }] }] });
    const read = () => (qc.getQueryData(["hunt", "u"]) as any).board[0].puzzles[0].given_answers;
    return { qc, read };
  };
  it("an optimistic edit keeps placed_on on every answer", async () => {
    const { qc, read } = seed();
    const o = editGivenOptions(qc, "u");
    const v = { puzzleId: 5, answerId: 1, answer: "ariel2" };
    await o.onMutate(v);
    expect(read().map((g: any) => [g.answer, g.placed_on])).toEqual([["ARIEL2", [11]], ["BAKER", []]]);
    o.onSettled(undefined, null, v);
  });
  it("an optimistic add gives the new items placed_on: [] and leaves the rest", async () => {
    const { qc, read } = seed();
    const o = addGivenOptions(qc, "u");
    const v = { puzzleId: 5, text: "x\ny", duplicates: "ask" as const, shown: ["CAROL", "DELTA"] };
    await o.onMutate(v);
    expect(read().map((g: any) => [g.answer, g.placed_on])).toEqual([["ARIEL", [11]], ["BAKER", []], ["CAROL", []], ["DELTA", []]]);
    o.onSettled(undefined, null, v);
  });
});

describe("friendlyError given-matching slugs", () => {
  it("words each refusal", () => {
    expect(friendlyError({ error: "bad_mini" }, 400)).toBe("That mini is no longer part of this puzzle — refresh and try again.");
    expect(friendlyError({ error: "bad_mode" }, 400)).toBe("That request wasn't understood — refresh and try again.");
    expect(friendlyError({ error: "bad_request" }, 400)).toBe("That request wasn't understood — refresh and try again.");
    expect(friendlyError({ error: "not_a_mini" }, 400)).toBe("That is not a mini.");
    expect(friendlyError({ error: "no_given_answers" }, 400)).toBe("This puzzle has no given answers.");
  });
  it("bad_count uses max when present and keeps the old sentence otherwise", () => {
    expect(friendlyError({ error: "bad_count", max: 200 }, 400)).toBe("The number must be between 1 and 200.");
    expect(friendlyError({ error: "bad_count" }, 400)).toBe("The number of answers must be between 1 and 50.");
  });
});

const ga = (id: number, placed: number[] = []) => ({ id, answer: `A${id}`, position: id, feeds_nothing: false, placed_on: placed });
const mini = (id: number) => ({ id, name: `m${id}`, given_expected: null, given_expected_confirmed: true });

describe("withGivenState", () => {
  const board = () => [
    { puzzles: [{ id: 5, given_answers: [ga(1)], mini_puzzles: [mini(10), mini(11)] }, { id: 6, given_answers: [ga(2)], mini_puzzles: [mini(10), mini(12)] }] },
    { puzzles: [{ id: 5, given_answers: [ga(1)], mini_puzzles: [mini(10), mini(11)] }] },
  ];
  it("updates every copy of the puzzle and only the named minis; other puzzles are untouched", () => {
    const b = board();
    const before = JSON.stringify(b);
    const out = withGivenState(b as any, 5, [ga(1, [10])], [{ id: 10, given_expected: 3, given_expected_confirmed: false }]) as any;
    expect(JSON.stringify(b)).toBe(before);
    for (const p of [out[0].puzzles[0], out[1].puzzles[0]]) {
      expect(p.given_answers[0].placed_on).toEqual([10]);
      expect(p.mini_puzzles.map((m: any) => [m.given_expected, m.given_expected_confirmed])).toEqual([[3, false], [null, true]]);
    }
    expect(out[0].puzzles[1].given_answers[0].id).toBe(2);
    expect(out[0].puzzles[1].mini_puzzles.map((m: any) => m.given_expected)).toEqual([null, null]);
  });
  it("leaves the minis alone when none are passed", () => {
    const out = withGivenState(board() as any, 5, [], undefined) as any;
    expect(out[0].puzzles[0].given_answers).toEqual([]);
    expect(out[0].puzzles[0].mini_puzzles[0].given_expected).toBeNull();
  });
});

describe("placement hooks", () => {
  const seed = () => {
    const qc = new QueryClient();
    qc.setQueryData(["hunt", "u"], { board: [{ puzzles: [{ id: 5, given_answers: [ga(1), ga(2)], mini_puzzles: [mini(10), mini(11)] }] }] });
    const puzzle = () => (qc.getQueryData(["hunt", "u"]) as any).board[0].puzzles[0];
    const placed = () => puzzle().given_answers.map((g: any) => g.placed_on);
    return { qc, puzzle, placed };
  };
  const opts = (qc: QueryClient) => placeGivenOptions(qc, "u");
  const vars = (answerId: number, miniId: number, shown: any[]) => ({ puzzleId: 5, op: { kind: "place" as const, answerId, miniId, mode: "add" as const }, shown });
  beforeEach(() => { vi.mocked(notifyError).mockClear(); });

  it("shows the list at once, then the server's list and minis", async () => {
    const { qc, puzzle, placed } = seed();
    const o = opts(qc);
    const v = vars(1, 10, [ga(1, [10]), ga(2)]);
    await o.onMutate(v);
    expect(placed()).toEqual([[10], []]);
    o.onSuccess({ given_answers: [ga(1, [10]), ga(2)], minis: [{ id: 10, given_expected: 2, given_expected_confirmed: true }] }, v);
    expect(puzzle().mini_puzzles[0].given_expected).toBe(2);
    expect(puzzle().mini_puzzles[1].given_expected).toBeNull();
    o.onSettled(undefined, null, v);
  });
  it("a failure restores the list and toasts once", async () => {
    const { qc, placed } = seed();
    const o = opts(qc);
    const v = vars(1, 10, [ga(1, [10]), ga(2)]);
    const ctx = await o.onMutate(v);
    o.onError(new ApiError("That answer isn't assigned there.", "not_placed", 400), v, ctx);
    o.onSettled(undefined, null, v);
    expect(placed()).toEqual([[], []]);
    expect(notifyError).toHaveBeenCalledTimes(1);
  });
  it("the request body is the placement, a remove, a clear and the feeds-nothing flag", async () => {
    const calls: [string, any][] = [];
    vi.stubGlobal("document", { cookie: "" });
    vi.stubGlobal("fetch", async (url: string, init: any) => { calls.push([url, JSON.parse(init.body)]); return { ok: true, status: 200, json: async () => ({}) }; });
    const qc = seed().qc;
    await placeGivenOptions(qc, "u").mutationFn(vars(1, 10, []));
    await placeGivenOptions(qc, "u").mutationFn({ puzzleId: 5, op: { kind: "remove", answerId: 1, miniId: 10 }, shown: [] });
    await placeGivenOptions(qc, "u").mutationFn({ puzzleId: 5, op: { kind: "clear", answerId: 1 }, shown: [] });
    await givenFeedsNothingOptions(qc, "u").mutationFn({ puzzleId: 5, answerId: 2, on: true, shown: [] });
    vi.unstubAllGlobals();
    expect(calls).toEqual([
      ["/api/puzzles/5/given/1/placement", { mini_id: 10, mode: "add" }],
      ["/api/puzzles/5/given/1/placement", { mini_id: 10, mode: "remove" }],
      ["/api/puzzles/5/given/1/placement", { mode: "clear" }],
      ["/api/puzzles/5/given/2/feeds_nothing", { on: true }],
    ]);
  });

  it("two placements in flight: the first response does not wipe the second's placement", async () => {
    const { qc, placed } = seed();
    const o = opts(qc);
    const a = vars(1, 10, [ga(1, [10]), ga(2)]);
    const b = vars(2, 11, [ga(1, [10]), ga(2, [11])]);
    const ca = await o.onMutate(a);
    const cb = await o.onMutate(b);
    expect(placed()).toEqual([[10], [11]]);
    o.onSuccess({ given_answers: [ga(1, [10]), ga(2)], minis: [] }, a);
    expect(placed()).toEqual([[10], [11]]);
    o.onSettled(undefined, null, a);
    expect(placed()).toEqual([[10], [11]]);
    o.onSuccess({ given_answers: [ga(1, [10]), ga(2, [11])], minis: [] }, b);
    o.onSettled(undefined, null, b);
    expect(placed()).toEqual([[10], [11]]);
    expect(ca).toBeDefined(); expect(cb).toBeDefined();
  });
  it("the first fails while the second is in flight: the second stays shown, one toast", async () => {
    const { qc, placed } = seed();
    const o = opts(qc);
    const a = vars(1, 10, [ga(1, [10]), ga(2)]);
    const b = vars(2, 11, [ga(1, [10]), ga(2, [11])]);
    const ca = await o.onMutate(a);
    await o.onMutate(b);
    o.onError(new ApiError("x", "bad_mini", 400), a, ca);
    o.onSettled(undefined, null, a);
    expect(placed()).toEqual([[10], [11]]);
    expect(notifyError).toHaveBeenCalledTimes(1);
    o.onSuccess({ given_answers: [ga(1), ga(2, [11])], minis: [] }, b);
    o.onSettled(undefined, null, b);
    expect(placed()).toEqual([[], [11]]);
  });
  it("counts return to zero: a later mutation behaves as a single one", async () => {
    const { qc, placed } = seed();
    const o = opts(qc);
    const a = vars(1, 10, [ga(1, [10]), ga(2)]);
    const b = vars(2, 11, [ga(1, [10]), ga(2, [11])]);
    await o.onMutate(a); await o.onMutate(b);
    o.onSettled(undefined, null, a); o.onSettled(undefined, null, b);
    const c = vars(1, 11, [ga(1, [11]), ga(2)]);
    const cc = await o.onMutate(c);
    o.onSuccess({ given_answers: [ga(1, [11]), ga(2, [])], minis: [] }, c);
    expect(placed()).toEqual([[11], []]);
    const d = vars(2, 10, [ga(1, [11]), ga(2, [10])]);
    const cd = await o.onMutate(d);
    o.onSettled(undefined, null, c);
    o.onError(new ApiError("x", "not_placed", 400), d, cd);
    o.onSettled(undefined, null, d);
    expect(placed()).toEqual([[11], []]);
    expect(cc).toBeDefined();
  });
});

describe("setGivenExpectedOptions", () => {
  const seed = () => {
    const qc = new QueryClient();
    qc.setQueryData(["hunt", "u"], { board: [
      { puzzles: [{ id: 5, given_answers: [], mini_puzzles: [mini(10), mini(11)] }] },
      { puzzles: [{ id: 5, given_answers: [], mini_puzzles: [mini(10), mini(11)] }] },
    ] });
    const pairs = () => ((qc.getQueryData(["hunt", "u"]) as any).board as any[]).map((g) =>
      g.puzzles[0].mini_puzzles.map((m: any) => [m.given_expected, m.given_expected_confirmed]));
    return { qc, pairs };
  };
  beforeEach(() => { vi.mocked(notifyError).mockClear(); });
  it("shows a guess as unconfirmed on every copy, and a null as confirmed", async () => {
    const { qc, pairs } = seed();
    const o = setGivenExpectedOptions(qc, "u");
    const a = { parentId: 5, miniId: 10, count: 3, guess: true };
    const b = { parentId: 5, miniId: 11, count: null, guess: true };
    await o.onMutate(a);
    expect(pairs()).toEqual([[[3, false], [null, true]], [[3, false], [null, true]]]);
    await o.onMutate(b);
    expect(pairs()[0][1]).toEqual([null, true]);
    o.onSettled(undefined, null, a); o.onSettled(undefined, null, b);
  });
  it("writes the returned pair, and restores the previous one with a toast on failure", async () => {
    const { qc, pairs } = seed();
    const o = setGivenExpectedOptions(qc, "u");
    const v = { parentId: 5, miniId: 10, count: 3, guess: false };
    const ctx = await o.onMutate(v);
    o.onSuccess({ given_expected: 4, given_expected_confirmed: true }, v);
    o.onSettled(undefined, null, v);
    expect(pairs()[1][0]).toEqual([4, true]);
    const w = { parentId: 5, miniId: 11, count: 9, guess: true };
    const cw = await o.onMutate(w);
    o.onError(new ApiError("x", "bad_count", 400), w, cw);
    o.onSettled(undefined, null, w);
    expect(pairs()[0][1]).toEqual([null, true]);
    expect(pairs()[0][0]).toEqual([4, true]);
    expect(notifyError).toHaveBeenCalledTimes(1);
    expect(ctx).toBeDefined();
  });
});

describe("givenWritesInFlight", () => {
  const seed = () => {
    const qc = new QueryClient();
    const board = () => ({ board: [{ puzzles: [
      { id: 5, given_answers: [ga(1), ga(2)], mini_puzzles: [mini(10), mini(11)] },
      { id: 6, given_answers: [ga(3)], mini_puzzles: [mini(20)] },
    ] }] });
    qc.setQueryData(["hunt", "u"], board());
    qc.setQueryData(["hunt", "other"], board());
    const refetch = vi.spyOn(qc, "invalidateQueries");
    return { qc, refetch };
  };
  const place = (puzzleId: number, answerId: number, miniId: number) =>
    ({ puzzleId, op: { kind: "place" as const, answerId, miniId, mode: "add" as const }, shown: [] });

  it("is true for the hunt from a write's start to the last one settling, and never for another hunt", async () => {
    const { qc, refetch } = seed();
    const o = placeGivenOptions(qc, "u");
    expect(givenWritesInFlight("u")).toBe(false);
    const a = place(5, 1, 10), b = place(5, 2, 11);
    await o.onMutate(a); await o.onMutate(b);
    expect(givenWritesInFlight("u")).toBe(true);
    expect(givenWritesInFlight("other")).toBe(false);
    o.onSettled(undefined, null, a);
    expect(givenWritesInFlight("u")).toBe(true);
    expect(refetch).not.toHaveBeenCalled();
    o.onSettled(undefined, null, b);
    expect(givenWritesInFlight("u")).toBe(false);
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(refetch).toHaveBeenCalledWith({ queryKey: ["hunt", "u"] });
  });
  it("writes on two puzzles of one hunt: the board is refetched only when both are done", async () => {
    const { qc, refetch } = seed();
    const o = placeGivenOptions(qc, "u");
    const a = place(5, 1, 10), b = place(6, 3, 20);
    await o.onMutate(a); await o.onMutate(b);
    o.onSettled(undefined, null, a);
    expect(givenWritesInFlight("u")).toBe(true);
    expect(refetch).not.toHaveBeenCalled();
    o.onSettled(undefined, null, b);
    expect(givenWritesInFlight("u")).toBe(false);
    expect(refetch).toHaveBeenCalledTimes(1);
  });
  it("a mini's expected count and feeds-nothing count too; a failure also ends the flight", async () => {
    const { qc, refetch } = seed();
    const e = setGivenExpectedOptions(qc, "u");
    const f = givenFeedsNothingOptions(qc, "u");
    const ev = { parentId: 5, miniId: 10, count: 3, guess: false };
    const fv = { puzzleId: 5, answerId: 2, on: true, shown: [] };
    const ce = await e.onMutate(ev);
    expect(givenWritesInFlight("u")).toBe(true);
    await f.onMutate(fv);
    e.onError(new ApiError("x", "bad_count", 400), ev, ce);
    e.onSettled(undefined, null, ev);
    expect(givenWritesInFlight("u")).toBe(true);
    expect(refetch).not.toHaveBeenCalled();
    f.onSettled(undefined, null, fv);
    expect(givenWritesInFlight("u")).toBe(false);
    expect(refetch).toHaveBeenCalledTimes(1);
  });
  it("an edit in flight with a later placement: its reply does not take the placement off, one refetch at the end", async () => {
    const { qc, refetch } = seed();
    const e = editGivenOptions(qc, "u");
    const o = placeGivenOptions(qc, "u");
    const shown = () => (qc.getQueryData(["hunt", "u"]) as any).board[0].puzzles[0].given_answers.map((g: any) => [g.answer, g.placed_on]);
    const ev = { puzzleId: 5, answerId: 1, answer: "one" };
    const pv = { ...place(5, 2, 11), shown: [{ ...ga(1), answer: "ONE" }, ga(2, [11])] };
    await e.onMutate(ev);
    expect(givenWritesInFlight("u")).toBe(true);
    await o.onMutate(pv);
    e.onSuccess({ given_answers: [{ ...ga(1), answer: "ONE" }, ga(2)] }, ev);
    e.onSettled(undefined, null, ev);
    expect(shown()).toEqual([["ONE", []], [ga(2).answer, [11]]]);
    expect(refetch).not.toHaveBeenCalled();
    o.onSettled(undefined, null, pv);
    expect(givenWritesInFlight("u")).toBe(false);
    expect(refetch).toHaveBeenCalledTimes(1);
  });
  it("an edit that fails alone is put back; one that fails under a later placement leaves the placement shown", async () => {
    const { qc } = seed();
    const e = editGivenOptions(qc, "u");
    const o = placeGivenOptions(qc, "u");
    const shown = () => (qc.getQueryData(["hunt", "u"]) as any).board[0].puzzles[0].given_answers.map((g: any) => [g.answer, g.placed_on]);
    const before = shown();
    const ev = { puzzleId: 5, answerId: 1, answer: "one" };
    const c1 = await e.onMutate(ev);
    e.onError(new ApiError("x", "bad_answer", 400), ev, c1);
    e.onSettled(undefined, null, ev);
    expect(shown()).toEqual(before);
    const c2 = await e.onMutate(ev);
    const pv = { ...place(5, 2, 11), shown: [{ ...ga(1), answer: "ONE" }, ga(2, [11])] };
    await o.onMutate(pv);
    e.onError(new ApiError("x", "bad_answer", 400), ev, c2);
    e.onSettled(undefined, null, ev);
    expect(shown()[1]).toEqual([ga(2).answer, [11]]);
    o.onSettled(undefined, null, pv);
  });
  it("a board response that arrives during a write is dropped; one that arrives after is used", async () => {
    const { qc } = seed();
    const server = { board: [{ puzzles: [{ id: 5, given_answers: [ga(1), ga(2)], mini_puzzles: [] }] }] };
    vi.stubGlobal("fetch", async () => ({ ok: true, status: 200, json: async () => server }));
    try {
      const o = placeGivenOptions(qc, "u");
      const pv = { ...place(5, 1, 10), shown: [ga(1, [10]), ga(2)] };
      await o.onMutate(pv);
      const shown = qc.getQueryData(["hunt", "u"]);
      // Whatever asked for it (the poll, a push): the board in hand is kept, as it is.
      expect(await fetchHuntBoard(qc, "u")).toBe(shown);
      // Another hunt's board is not held back by this hunt's write.
      expect(await fetchHuntBoard(qc, "other")).toBe(server);
      o.onSettled(undefined, null, pv);
      expect(await fetchHuntBoard(qc, "u")).toBe(server);
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("a placement that fails while an expected count is in flight is still put back", async () => {
    const { qc, refetch } = seed();
    const e = setGivenExpectedOptions(qc, "u");
    const o = placeGivenOptions(qc, "u");
    const placed = () => (qc.getQueryData(["hunt", "u"]) as any).board[0].puzzles[0].given_answers.map((g: any) => g.placed_on);
    const ev = { parentId: 5, miniId: 10, count: 3, guess: false };
    const pv = { ...place(5, 1, 10), shown: [ga(1, [10]), ga(2)] };
    await e.onMutate(ev);
    const cp = await o.onMutate(pv);
    expect(placed()).toEqual([[10], []]);
    o.onError(new ApiError("x", "bad_mini", 400), pv, cp);
    o.onSettled(undefined, null, pv);
    expect(placed()).toEqual([[], []]);
    expect(refetch).not.toHaveBeenCalled();
    e.onSettled(undefined, null, ev);
    expect(refetch).toHaveBeenCalledTimes(1);
  });
});

describe("rebuildGivenMatchingOptions", () => {
  const withFetch = (body: unknown) => {
    vi.stubGlobal("document", { cookie: "" });
    vi.stubGlobal("fetch", async () => ({ ok: true, status: 200, json: async () => body }));
  };
  it("resolves to the problems", async () => {
    withFetch({ ok: true, problems: ["x"] });
    const o = rebuildGivenMatchingOptions(new QueryClient(), "u");
    expect(await o.mutationFn({ puzzleId: 5 })).toEqual({ ok: true, problems: ["x"] });
    vi.unstubAllGlobals();
  });
  it("rejects a 200 that says ok: false", async () => {
    withFetch({ ok: false, error: "internal_error" });
    const o = rebuildGivenMatchingOptions(new QueryClient(), "u");
    await expect(o.mutationFn({ puzzleId: 5 })).rejects.toThrow("The matching tab could not be rebuilt. Try again.");
    vi.unstubAllGlobals();
  });
});
