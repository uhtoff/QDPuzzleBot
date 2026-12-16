import { describe, expect, it } from "vitest";
import type { Puzzle } from "../types";
import { nextSort, sortPuzzles, type PuzzleSort } from "./puzzleSort";

let nextId = 1;
function mk(p: Partial<Puzzle>): Puzzle {
  return {
    id: nextId++,
    name: "x",
    solution: null,
    status: null,
    priority: null,
    puzzle_type: null,
    solved: false,
    meta_kind: null,
    rounds: [],
    ...p,
  } as unknown as Puzzle;
}

const names = (ps: Puzzle[]) => ps.map((p) => p.name);
const by = (column: NonNullable<PuzzleSort>["column"], dir: "asc" | "desc" = "asc"): PuzzleSort => ({ column, dir });

describe("nextSort", () => {
  it("cycles ascending, descending, then back to the usual order", () => {
    const a = nextSort(null, "name");
    expect(a).toEqual({ column: "name", dir: "asc" });
    const d = nextSort(a, "name");
    expect(d).toEqual({ column: "name", dir: "desc" });
    expect(nextSort(d, "name")).toBeNull();
  });

  it("starts a different column ascending", () => {
    expect(nextSort({ column: "name", dir: "desc" }, "len")).toEqual({ column: "len", dir: "asc" });
  });
});

describe("sortPuzzles", () => {
  it("keeps the usual order without a sort: unsolved first, then priority, then id", () => {
    const ps = [
      mk({ name: "solvedHigh", solved: true, priority: "high" }),
      mk({ name: "low", priority: "low" }),
      mk({ name: "veryHigh", priority: "very high" }),
      mk({ name: "low2", priority: "low" }),
    ];
    expect(names(sortPuzzles(ps))).toEqual(["veryHigh", "low", "low2", "solvedHigh"]);
    expect(names(sortPuzzles(ps, null, null))).toEqual(["veryHigh", "low", "low2", "solvedHigh"]);
  });

  it("sorts by name A to Z ignoring case, and reverses", () => {
    const ps = [mk({ name: "banana", priority: "very high" }), mk({ name: "Apple" }), mk({ name: "cherry" })];
    expect(names(sortPuzzles(ps, null, by("name")))).toEqual(["Apple", "banana", "cherry"]);
    expect(names(sortPuzzles(ps, null, by("name", "desc")))).toEqual(["cherry", "banana", "Apple"]);
  });

  it("files a name under the word after a leading The, A or An", () => {
    const ps = [mk({ name: "Wyvern" }), mk({ name: "The Withered Lover" }), mk({ name: "Wheel" }), mk({ name: "A Torso" })];
    expect(names(sortPuzzles(ps, null, by("name")))).toEqual(["A Torso", "Wheel", "The Withered Lover", "Wyvern"]);
  });

  it("sorts a solution as written, The included", () => {
    const ps = [mk({ name: "1", solution: "WHEEL" }), mk({ name: "2", solution: "THE END" })];
    expect(names(sortPuzzles(ps, null, by("solution")))).toEqual(["2", "1"]);
  });

  it("puts accented names next to their plain spelling", () => {
    const ps = [mk({ name: "Fig" }), mk({ name: "Éclair" }), mk({ name: "Date" }), mk({ name: "Eel" })];
    expect(names(sortPuzzles(ps, null, by("name")))).toEqual(["Date", "Éclair", "Eel", "Fig"]);
  });

  it("sorts by solution with unsolved ones last in both directions", () => {
    const ps = [mk({ name: "none", priority: "very high" }), mk({ name: "b", solution: "BETA" }), mk({ name: "a", solution: "ALPHA" })];
    expect(names(sortPuzzles(ps, null, by("solution")))).toEqual(["a", "b", "none"]);
    expect(names(sortPuzzles(ps, null, by("solution", "desc")))).toEqual(["b", "a", "none"]);
  });

  it("sorts by answer length counting letters and digits, blanks last", () => {
    const ps = [
      mk({ name: "none", priority: "very high" }),
      mk({ name: "four", solution: "AB CD" }),
      mk({ name: "one", solution: "X" }),
      mk({ name: "three", solution: "ABC" }),
    ];
    expect(names(sortPuzzles(ps, null, by("len")))).toEqual(["one", "three", "four", "none"]);
    expect(names(sortPuzzles(ps, null, by("len", "desc")))).toEqual(["four", "three", "one", "none"]);
  });

  it("sorts by status in workflow order, whatever the case; unknown after, blank last", () => {
    const ps = [
      mk({ name: "blank", priority: "very high" }),
      mk({ name: "stuck", status: "stuck" }),
      mk({ name: "weird", status: "weird" }),
      mk({ name: "progress", status: "In Progress" }),
      mk({ name: "unstarted", status: "unstarted" }),
      mk({ name: "solved", status: "solved", solved: true }),
    ];
    expect(names(sortPuzzles(ps, null, by("status")))).toEqual(["unstarted", "progress", "stuck", "solved", "weird", "blank"]);
    expect(names(sortPuzzles(ps, null, by("status", "desc")))).toEqual(["weird", "solved", "stuck", "progress", "unstarted", "blank"]);
  });

  it("sorts by priority most urgent first, unset last both ways", () => {
    const ps = [
      mk({ name: "unset" }),
      mk({ name: "low", priority: "low" }),
      mk({ name: "veryHigh", priority: "very high" }),
      mk({ name: "medium", priority: "medium" }),
      mk({ name: "high", priority: "high" }),
    ];
    expect(names(sortPuzzles(ps, null, by("priority")))).toEqual(["veryHigh", "high", "medium", "low", "unset"]);
    expect(names(sortPuzzles(ps, null, by("priority", "desc")))).toEqual(["low", "medium", "high", "veryHigh", "unset"]);
  });

  it("sorts by type text A to Z, blank last both ways", () => {
    const ps = [mk({ name: "none", priority: "very high" }), mk({ name: "word", puzzle_type: "word" }), mk({ name: "Logic", puzzle_type: "Logic" })];
    expect(names(sortPuzzles(ps, null, by("type")))).toEqual(["Logic", "word", "none"]);
    expect(names(sortPuzzles(ps, null, by("type", "desc")))).toEqual(["word", "Logic", "none"]);
  });

  it("does not sink solved puzzles once a column is chosen", () => {
    const ps = [mk({ name: "banana" }), mk({ name: "Apple", solved: true })];
    expect(names(sortPuzzles(ps, null, by("name")))).toEqual(["Apple", "banana"]);
  });

  it("breaks ties with the usual order", () => {
    const ps = [mk({ name: "lowTie", solution: "SAME", priority: "low" }), mk({ name: "highTie", solution: "SAME", priority: "high" })];
    expect(names(sortPuzzles(ps, null, by("solution")))).toEqual(["highTie", "lowTie"]);
  });

  it("keeps the group's target puzzle on top whatever the sort", () => {
    const ps = [
      mk({ name: "banana" }),
      mk({ name: "zzz", rounds: [{ group_code: "G", is_target_of: true }] as Puzzle["rounds"] }),
      mk({ name: "apple" }),
    ];
    expect(names(sortPuzzles(ps, "G", by("name")))).toEqual(["zzz", "apple", "banana"]);
    expect(names(sortPuzzles(ps, "G", by("name", "desc")))).toEqual(["zzz", "banana", "apple"]);
  });

  it("sorts by activity, most recent first, using the newest of chat, sheet edit and live feed", () => {
    const ps = [
      mk({ name: "chatOld", last_activity: { at: "2026-12-13T10:00:00Z", author: null } }),
      mk({ name: "quiet" }),
      mk({ name: "sheetNew", activity: { bar_minutes: 5, full_chat: 5, bars: [], last_sheet_edit_at: "2026-12-13T12:00:00Z" } }),
      mk({
        name: "liveNewest",
        channel_id: "c1",
        last_activity: { at: "2026-12-13T09:00:00Z", author: null },
      }),
    ];
    const live = { c1: { at: "2026-12-13T13:00:00Z", author: null } };
    expect(names(sortPuzzles(ps, null, by("activity"), live))).toEqual(["liveNewest", "sheetNew", "chatOld", "quiet"]);
    expect(names(sortPuzzles(ps, null, by("activity", "desc"), live))).toEqual(["chatOld", "sheetNew", "liveNewest", "quiet"]);
    // Without the live feed, liveNewest falls back to its own (oldest) chat stamp.
    expect(names(sortPuzzles(ps, null, by("activity")))).toEqual(["sheetNew", "chatOld", "liveNewest", "quiet"]);
  });
});
