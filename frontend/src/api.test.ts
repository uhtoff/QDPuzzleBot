import { describe, expect, it } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { ApiError, addGivenOptions, editGivenOptions, deleteRoundBody, friendlyError, givenErrorToasts, withSolveApplied } from "./api";

describe("friendlyError sheet-mode slugs", () => {
  it("explains each sheet-mode refusal in plain English", () => {
    expect(friendlyError({ error: "sheet_mode_locked" }, 409)).toBe(
      "This hunt already has puzzles or groups, so its sheet mode can't be changed.",
    );
    expect(friendlyError({ error: "files_mode_no_solved_sheet" }, 409)).toBe(
      "Hunts with one spreadsheet per puzzle don't use a solved spreadsheet.",
    );
    expect(friendlyError({ error: "bad_sheet_mode" }, 400)).toMatch(/tabs or files/);
    expect(friendlyError({ error: "sheet_mode_failed" }, 502)).toMatch(/sheet mode/);
  });

  it("still falls back to the raw slug for an unknown error", () => {
    expect(friendlyError({ error: "something_new" }, 500)).toBe("something_new");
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

describe("friendlyError teams_still_playing", () => {
  it("shows the server's message, with a fallback", () => {
    const msg = "2 team(s) are still playing **Big Hunt** — archive their servers to the hub first.";
    expect(friendlyError({ error: "teams_still_playing", message: msg }, 409)).toBe(msg);
    expect(friendlyError({ error: "teams_still_playing" }, 409)).toMatch(/archive their servers/);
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
    await editGivenOptions(qc, "u").onMutate({ puzzleId: 5, answerId: 1, answer: "ariel2" });
    expect(read().map((g: any) => [g.answer, g.placed_on])).toEqual([["ARIEL2", [11]], ["BAKER", []]]);
  });
  it("an optimistic add gives the new items placed_on: [] and leaves the rest", async () => {
    const { qc, read } = seed();
    await addGivenOptions(qc, "u").onMutate({ puzzleId: 5, text: "x\ny", duplicates: "ask", shown: ["CAROL", "DELTA"] });
    expect(read().map((g: any) => [g.answer, g.placed_on])).toEqual([["ARIEL", [11]], ["BAKER", []], ["CAROL", []], ["DELTA", []]]);
  });
});
