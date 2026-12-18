import { describe, expect, it } from "vitest";
import {
  applyGivenOps, checkGivenExpectedInput, givenHint, givenOverfill, givenOverfillPrompt, givenRows,
  givenTap, givenTotals, reconcileGivenSelection, type GivenSelection,
} from "./givenMatching";
import {
  ARIEL, BAKER, CAROL, DELTA, givenFixture, MOCK_SOUP, MOCK_TURTLE, OXTAIL, SPLIT_PEA,
} from "./givenMatchingFixture";
import { givenCount } from "./matching";

const NONE: GivenSelection = { kind: "none" };
const ans = (id: number): GivenSelection => ({ kind: "answer", id });
const fill = (miniId: number): GivenSelection => ({ kind: "fill", miniId });
const placedOn = (p: ReturnType<typeof givenFixture>, id: number) => p.given_answers!.find((a) => a.id === id)!.placed_on;

describe("the fixture counts", () => {
  const fx = givenFixture();
  const mini = (id: number) => fx.mini_puzzles.find((m) => m.id === id)!;
  it("Split Pea", () => expect(givenCount(mini(SPLIT_PEA), fx.given_answers!)).toEqual({
    groupId: SPLIT_PEA, assigned: 2, pending: 0, expected: 2, confirmed: true, need: 0 }));
  it("Oxtail", () => expect(givenCount(mini(OXTAIL), fx.given_answers!)).toEqual({
    groupId: OXTAIL, assigned: 1, pending: 0, expected: 1, confirmed: false, need: 0 }));
  it("Mock Turtle", () => expect(givenCount(mini(MOCK_TURTLE), fx.given_answers!)).toEqual({
    groupId: MOCK_TURTLE, assigned: 1, pending: 0, expected: null, confirmed: true, need: null }));
});

describe("givenRows", () => {
  const fx = givenFixture();
  it("unplaced: only DELTA", () => {
    expect(givenRows(fx, "unplaced", "")).toEqual([
      { id: DELTA, answer: "DELTA", length: 5, on: [], feedsNothing: false, pending: false }]);
  });
  it("all: position order, on in mini order", () => {
    const rows = givenRows(fx, "all", "");
    expect(rows.map((r) => r.id)).toEqual([ARIEL, BAKER, CAROL, DELTA, MOCK_SOUP]);
    expect(rows[1].on).toEqual([{ id: SPLIT_PEA, name: "Split Pea" }, { id: OXTAIL, name: "Oxtail" }]);
    expect(rows[2].feedsNothing).toBe(true);
  });
  it("on follows mini order even when placed_on is reversed", () => {
    const p = givenFixture();
    p.given_answers![1].placed_on = [OXTAIL, SPLIT_PEA];
    expect(givenRows(p, "all", "")[1].on.map((m) => m.id)).toEqual([SPLIT_PEA, OXTAIL]);
  });
  it("rows follow position, not array order", () => {
    const p = givenFixture();
    p.given_answers!.reverse();
    expect(givenRows(p, "all", "").map((r) => r.id)).toEqual([ARIEL, BAKER, CAROL, DELTA, MOCK_SOUP]);
  });
  it("feeds_nothing: only CAROL", () => expect(givenRows(fx, "feeds_nothing", "").map((r) => r.id)).toEqual([CAROL]));
  it("find is trimmed, case-insensitive, within the filter; length excludes spaces", () => {
    const rows = givenRows(fx, "all", "  turtle ");
    expect(rows.map((r) => r.id)).toEqual([MOCK_SOUP]);
    expect(rows[0].length).toBe(14);
    expect(givenRows(fx, "unplaced", "turtle")).toEqual([]);
    expect(givenRows(fx, "unplaced", "dEl").map((r) => r.id)).toEqual([DELTA]);
  });
  it("a placed_on id that is no mini is ignored and does not place", () => {
    const p = givenFixture();
    p.given_answers![3].placed_on = [999];
    const row = givenRows(p, "unplaced", "")[0];
    expect(row.id).toBe(DELTA);
    expect(row.on).toEqual([]);
  });
  it("a negative id is pending", () => {
    const p = givenFixture();
    p.given_answers!.push({ id: -1, answer: "NEW", position: 6, feeds_nothing: false, placed_on: [] });
    const row = givenRows(p, "all", "").find((r) => r.id === -1)!;
    expect(row.pending).toBe(true);
    expect(givenRows(p, "all", "").find((r) => r.id === ARIEL)!.pending).toBe(false);
  });
});

describe("givenTotals", () => {
  it("fixture", () => expect(givenTotals(givenFixture())).toEqual({ stillNeeded: 0, unplaced: 1 }));
  it("sums positive needs, over-filled adds nothing and subtracts nothing", () => {
    const p = givenFixture();
    p.mini_puzzles[0].given_expected = 4; // need 2
    p.mini_puzzles[1].given_expected = 1;
    p.given_answers![0].placed_on = [SPLIT_PEA, OXTAIL]; // Oxtail now has 2: need -1
    expect(givenTotals(p)).toEqual({ stillNeeded: 2, unplaced: 1 });
  });
});

describe("givenTap", () => {
  const fx = givenFixture();
  it("none + answer selects", () => expect(givenTap(NONE, { kind: "answer", id: DELTA }, fx)).toEqual({ sel: ans(DELTA), ops: [] }));
  it("same answer deselects", () => expect(givenTap(ans(DELTA), { kind: "answer", id: DELTA }, fx)).toEqual({ sel: NONE, ops: [] }));
  it("another answer reselects", () => expect(givenTap(ans(DELTA), { kind: "answer", id: ARIEL }, fx)).toEqual({ sel: ans(ARIEL), ops: [] }));
  it("answer + mini it is on alone: none, no ops", () =>
    expect(givenTap(ans(ARIEL), { kind: "mini", id: SPLIT_PEA }, fx)).toEqual({ sel: NONE, ops: [] }));
  it("unplaced answer + mini: place add", () =>
    expect(givenTap(ans(DELTA), { kind: "mini", id: SPLIT_PEA }, fx)).toEqual({
      sel: NONE, ops: [{ kind: "place", answerId: DELTA, miniId: SPLIT_PEA, mode: "add" }] }));
  it("flagged answer + mini: place add", () =>
    expect(givenTap(ans(CAROL), { kind: "mini", id: OXTAIL }, fx)).toEqual({
      sel: NONE, ops: [{ kind: "place", answerId: CAROL, miniId: OXTAIL, mode: "add" }] }));
  it("answer on another mini + mini: a move, place only", () =>
    expect(givenTap(ans(ARIEL), { kind: "mini", id: OXTAIL }, fx)).toEqual({
      sel: NONE, ops: [{ kind: "place", answerId: ARIEL, miniId: OXTAIL, mode: "only" }] }));
  it("answer on that mini and others, tapped onto that mini: place only", () =>
    expect(givenTap(ans(BAKER), { kind: "mini", id: SPLIT_PEA }, fx)).toEqual({
      sel: NONE, ops: [{ kind: "place", answerId: BAKER, miniId: SPLIT_PEA, mode: "only" }] }));
  it("answer + feedsNothing", () => {
    expect(givenTap(ans(DELTA), { kind: "feedsNothing" }, fx)).toEqual({
      sel: NONE, ops: [{ kind: "feedsNothing", answerId: DELTA, on: true }] });
    expect(givenTap(ans(CAROL), { kind: "feedsNothing" }, fx)).toEqual({ sel: NONE, ops: [] });
  });
  it("answer + unplace", () => {
    expect(givenTap(ans(BAKER), { kind: "unplace" }, fx)).toEqual({ sel: NONE, ops: [{ kind: "clear", answerId: BAKER }] });
    expect(givenTap(ans(CAROL), { kind: "unplace" }, fx)).toEqual({
      sel: NONE, ops: [{ kind: "feedsNothing", answerId: CAROL, on: false }] });
    expect(givenTap(ans(DELTA), { kind: "unplace" }, fx)).toEqual({ sel: NONE, ops: [] });
  });
  it("none + mini fills; fill toggles", () => {
    expect(givenTap(NONE, { kind: "mini", id: OXTAIL }, fx)).toEqual({ sel: fill(OXTAIL), ops: [] });
    expect(givenTap(fill(OXTAIL), { kind: "mini", id: OXTAIL }, fx)).toEqual({ sel: NONE, ops: [] });
    expect(givenTap(fill(OXTAIL), { kind: "mini", id: SPLIT_PEA }, fx)).toEqual({ sel: fill(SPLIT_PEA), ops: [] });
  });
  it("fill + answer: remove if on that mini, else add; stays in fill", () => {
    expect(givenTap(fill(SPLIT_PEA), { kind: "answer", id: ARIEL }, fx)).toEqual({
      sel: fill(SPLIT_PEA), ops: [{ kind: "remove", answerId: ARIEL, miniId: SPLIT_PEA }] });
    expect(givenTap(fill(SPLIT_PEA), { kind: "answer", id: DELTA }, fx)).toEqual({
      sel: fill(SPLIT_PEA), ops: [{ kind: "place", answerId: DELTA, miniId: SPLIT_PEA, mode: "add" }] });
    expect(givenTap(fill(SPLIT_PEA), { kind: "answer", id: CAROL }, fx)).toEqual({
      sel: fill(SPLIT_PEA), ops: [{ kind: "place", answerId: CAROL, miniId: SPLIT_PEA, mode: "add" }] });
  });
  it("fill + feedsNothing / unplace: none, no ops", () => {
    expect(givenTap(fill(SPLIT_PEA), { kind: "feedsNothing" }, fx)).toEqual({ sel: NONE, ops: [] });
    expect(givenTap(fill(SPLIT_PEA), { kind: "unplace" }, fx)).toEqual({ sel: NONE, ops: [] });
  });
  it("none + feedsNothing / unplace: unchanged", () => {
    expect(givenTap(NONE, { kind: "feedsNothing" }, fx)).toEqual({ sel: NONE, ops: [] });
    expect(givenTap(NONE, { kind: "unplace" }, fx)).toEqual({ sel: NONE, ops: [] });
  });
  it("answer + a mini that does not exist: unchanged", () =>
    expect(givenTap(ans(DELTA), { kind: "mini", id: 999 }, fx)).toEqual({ sel: ans(DELTA), ops: [] }));
  it("an answer that does not exist is unchanged", () => {
    expect(givenTap(NONE, { kind: "answer", id: 999 }, fx)).toEqual({ sel: NONE, ops: [] });
    expect(givenTap(fill(SPLIT_PEA), { kind: "answer", id: 999 }, fx)).toEqual({ sel: fill(SPLIT_PEA), ops: [] });
  });
  it("a mini that does not exist cannot be filled", () =>
    expect(givenTap(NONE, { kind: "mini", id: 999 }, fx)).toEqual({ sel: NONE, ops: [] }));
  it("a temporary answer cannot be selected or operated on", () => {
    const p = givenFixture();
    p.given_answers!.push({ id: -3, answer: "NEW", position: 6, feeds_nothing: false, placed_on: [] });
    expect(givenTap(NONE, { kind: "answer", id: -3 }, p)).toEqual({ sel: NONE, ops: [] });
    expect(givenTap(fill(SPLIT_PEA), { kind: "answer", id: -3 }, p)).toEqual({ sel: fill(SPLIT_PEA), ops: [] });
    expect(givenTap(ans(-3), { kind: "mini", id: SPLIT_PEA }, p)).toEqual({ sel: ans(-3), ops: [] });
  });
  it("a selected answer that has vanished: tapping a mini does nothing", () =>
    expect(givenTap(ans(999), { kind: "mini", id: SPLIT_PEA }, fx)).toEqual({ sel: ans(999), ops: [] }));
});

describe("reconcileGivenSelection", () => {
  const fx = givenFixture();
  it("keeps what exists", () => {
    expect(reconcileGivenSelection(ans(DELTA), fx)).toEqual(ans(DELTA));
    expect(reconcileGivenSelection(fill(OXTAIL), fx)).toEqual(fill(OXTAIL));
    expect(reconcileGivenSelection(NONE, fx)).toEqual(NONE);
  });
  it("drops what is gone", () => {
    expect(reconcileGivenSelection(ans(999), fx)).toEqual(NONE);
    expect(reconcileGivenSelection(fill(999), fx)).toEqual(NONE);
  });
});

describe("applyGivenOps", () => {
  it("place add appends in mini order and clears the flag", () => {
    const p = givenFixture();
    p.given_answers![1].placed_on = [OXTAIL]; // BAKER on Oxtail only
    const out = applyGivenOps(p, [{ kind: "place", answerId: BAKER, miniId: SPLIT_PEA, mode: "add" }]);
    expect(out.given_answers.find((a) => a.id === BAKER)!.placed_on).toEqual([SPLIT_PEA, OXTAIL]);
    const flagged = applyGivenOps(givenFixture(), [{ kind: "place", answerId: CAROL, miniId: OXTAIL, mode: "add" }]);
    expect(flagged.given_answers.find((a) => a.id === CAROL)).toMatchObject({ placed_on: [OXTAIL], feeds_nothing: false });
  });
  it("place only sets it alone", () => {
    const out = applyGivenOps(givenFixture(), [{ kind: "place", answerId: BAKER, miniId: MOCK_TURTLE, mode: "only" }]);
    expect(out.given_answers.find((a) => a.id === BAKER)!.placed_on).toEqual([MOCK_TURTLE]);
  });
  it("remove, clear, feedsNothing on and off", () => {
    const g = (ops: Parameters<typeof applyGivenOps>[1]) => applyGivenOps(givenFixture(), ops).given_answers;
    expect(g([{ kind: "remove", answerId: BAKER, miniId: SPLIT_PEA }]).find((a) => a.id === BAKER)!.placed_on).toEqual([OXTAIL]);
    expect(g([{ kind: "clear", answerId: BAKER }]).find((a) => a.id === BAKER)!.placed_on).toEqual([]);
    expect(g([{ kind: "feedsNothing", answerId: BAKER, on: true }]).find((a) => a.id === BAKER))
      .toMatchObject({ placed_on: [], feeds_nothing: true });
    expect(g([{ kind: "feedsNothing", answerId: CAROL, on: false }]).find((a) => a.id === CAROL))
      .toMatchObject({ feeds_nothing: false });
  });
  it("never mutates its input", () => {
    const p = givenFixture();
    const clone = structuredClone(p);
    const out = applyGivenOps(p, [{ kind: "clear", answerId: BAKER }, { kind: "place", answerId: DELTA, miniId: OXTAIL, mode: "add" }]);
    expect(p).toEqual(clone);
    expect(out.given_answers).not.toBe(p.given_answers);
    expect(out.given_answers[0]).not.toBe(p.given_answers![0]);
  });
  it("ignores unknown answers, unknown minis and temporary ids", () => {
    const p = givenFixture();
    p.given_answers!.push({ id: -2, answer: "NEW", position: 6, feeds_nothing: false, placed_on: [] });
    const out = applyGivenOps(p, [
      { kind: "place", answerId: 999, miniId: SPLIT_PEA, mode: "add" },
      { kind: "place", answerId: DELTA, miniId: 999, mode: "add" },
      { kind: "place", answerId: -2, miniId: SPLIT_PEA, mode: "add" },
      { kind: "clear", answerId: -2 },
    ]);
    expect(out.given_answers).toEqual(p.given_answers);
  });
  it("applies ops in order", () => {
    const out = applyGivenOps(givenFixture(), [
      { kind: "place", answerId: DELTA, miniId: SPLIT_PEA, mode: "add" },
      { kind: "clear", answerId: DELTA },
      { kind: "place", answerId: DELTA, miniId: OXTAIL, mode: "add" },
    ]);
    expect(out.given_answers.find((a) => a.id === DELTA)!.placed_on).toEqual([OXTAIL]);
  });
  it("tap then apply: a move leaves the answer on the one mini", () => {
    const p = givenFixture();
    const { ops } = givenTap(ans(BAKER), { kind: "mini", id: SPLIT_PEA }, p);
    expect(placedOn({ ...p, given_answers: applyGivenOps(p, ops).given_answers }, BAKER)).toEqual([SPLIT_PEA]);
  });
});

describe("givenOverfill", () => {
  const fx = givenFixture();
  it("confirmed and full: the mini and its count before", () => {
    const r = givenOverfill(fx, { kind: "place", answerId: DELTA, miniId: SPLIT_PEA, mode: "add" });
    expect(r?.mini.id).toBe(SPLIT_PEA);
    expect(r?.before).toMatchObject({ assigned: 2, expected: 2, confirmed: true, need: 0 });
  });
  it("a guess: null", () => expect(givenOverfill(fx, { kind: "place", answerId: DELTA, miniId: OXTAIL, mode: "add" })).toBeNull());
  it("no count: null", () => expect(givenOverfill(fx, { kind: "place", answerId: DELTA, miniId: MOCK_TURTLE, mode: "add" })).toBeNull());
  it("already there: null", () => {
    expect(givenOverfill(fx, { kind: "place", answerId: ARIEL, miniId: SPLIT_PEA, mode: "only" })).toBeNull();
    expect(givenOverfill(fx, { kind: "place", answerId: BAKER, miniId: SPLIT_PEA, mode: "only" })).toBeNull();
  });
  it("other ops: null", () => {
    expect(givenOverfill(fx, { kind: "remove", answerId: ARIEL, miniId: SPLIT_PEA })).toBeNull();
    expect(givenOverfill(fx, { kind: "clear", answerId: ARIEL })).toBeNull();
    expect(givenOverfill(fx, { kind: "feedsNothing", answerId: DELTA, on: true })).toBeNull();
  });
  it("a move onto a full confirmed mini is over-fill", () => {
    const r = givenOverfill(fx, { kind: "place", answerId: MOCK_SOUP, miniId: SPLIT_PEA, mode: "only" });
    expect(r?.mini.id).toBe(SPLIT_PEA);
  });
});

describe("givenOverfillPrompt", () => {
  it("copy", () => {
    const p = givenFixture();
    const before = givenCount(p.mini_puzzles[0], p.given_answers!);
    expect(givenOverfillPrompt(p.mini_puzzles[0], before, "DELTA")).toEqual({
      title: "Over the expected count",
      message: "Split Pea expects 2 given answers and already has 2. Place DELTA there anyway?",
      confirmLabel: "Place anyway",
    });
  });
});

describe("checkGivenExpectedInput", () => {
  const MSG = "Enter a number from 1 to 200, a number followed by ? for a guess, or leave empty.";
  it("rejects", () => {
    for (const t of ["0", "201", "abc", "3??", "-1"]) expect(checkGivenExpectedInput(t)).toEqual({ ok: false, message: MSG });
  });
  it("accepts", () => {
    expect(checkGivenExpectedInput("200")).toEqual({ ok: true, count: 200, guess: false });
    expect(checkGivenExpectedInput(" 1 ")).toEqual({ ok: true, count: 1, guess: false });
    expect(checkGivenExpectedInput("9?")).toEqual({ ok: true, count: 9, guess: true });
    expect(checkGivenExpectedInput("")).toEqual({ ok: true, count: null, guess: false });
    expect(checkGivenExpectedInput("  ")).toEqual({ ok: true, count: null, guess: false });
  });
});

describe("givenHint", () => {
  const fx = givenFixture();
  it("none", () => expect(givenHint(NONE, fx)).toBe("Tap an answer, then a mini. Or tap a mini to fill it."));
  it("answer", () => expect(givenHint(ans(MOCK_SOUP), fx)).toBe("Now tap a mini for MOCK TURTLE SOUP."));
  it("fill", () => expect(givenHint(fill(OXTAIL), fx)).toBe("Filling Oxtail: tap answers to add or take off."));
  it("vanished selection: the none hint", () => {
    expect(givenHint(ans(999), fx)).toBe(givenHint(NONE, fx));
    expect(givenHint(fill(999), fx)).toBe(givenHint(NONE, fx));
  });
});
