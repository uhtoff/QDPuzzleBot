import { describe, expect, it } from "vitest";
import type { BoardGroup, Puzzle } from "../types";
import {
  fileLabel,
  groupCanHaveFile,
  inFileOf,
  moveTargets,
  sheetChoicesForNewTarget,
  sheetsFoldCarries,
  sheetsToCollect,
} from "./groupFile";

type Place = Puzzle["sheet_file"];
const own = (file: string): Place => ({ kind: "own", file_id: file, groups: [] });
const inGroup = (file: string, ...ids: number[]): Place => ({
  kind: "group",
  file_id: file,
  groups: ids.map((id) => ({ id, name: `G${id}` })),
});
const tab: Place = { kind: "hunt", file_id: "", groups: [] };

function puzzle(id: number, sheet_file: Place, extra: Partial<Puzzle> = {}): Puzzle {
  return { id, name: `P${id}`, sheet_file, solved: false, on_solved_sheet: false, rounds: [], ...extra } as Puzzle;
}

function group(id: number, puzzles: Puzzle[], extra: Partial<BoardGroup> = {}): BoardGroup {
  return { tag_group_id: id, name: `G${id}`, target_puzzle_id: 100, puzzles, file_url: null, ...extra } as BoardGroup;
}

describe("fileLabel", () => {
  it("names one group, and two in full", () => {
    expect(fileLabel(["Plum"], true)).toBe("Plum's file");
    expect(fileLabel(["Sideshow Alley", "Big Top"], true)).toBe("Sideshow Alley and Big Top's file");
  });

  it("shows the first two and a count where space is short", () => {
    expect(fileLabel(["Sideshow Alley", "Big Top", "C", "D", "E"], true)).toBe(
      "Sideshow Alley, Big Top and 3 more's file",
    );
    expect(fileLabel(["A", "B", "C"], true)).toBe("A, B and 1 more's file");
  });

  it("lists every group where there is room", () => {
    expect(fileLabel(["A", "B", "C", "D"], false)).toBe("A, B, C and D's file");
    expect(fileLabel(["A", "B"], false)).toBe("A and B's file");
  });

  it("has words for a file whose groups are not known", () => {
    expect(fileLabel([], true)).toBe("a group's file");
  });
});

describe("inFileOf", () => {
  it("is true for any group sharing the file, and only for a group's file", () => {
    expect(inFileOf(puzzle(1, inGroup("F", 7, 8)), 8)).toBe(true);
    expect(inFileOf(puzzle(1, inGroup("F", 7, 8)), 9)).toBe(false);
    expect(inFileOf(puzzle(1, own("F")), 7)).toBe(false);
    expect(inFileOf(puzzle(1, null), 7)).toBe(false);
  });
});

describe("sheetsToCollect", () => {
  it("is every member with a sheet that is not in the group's file yet", () => {
    const g = group(
      7,
      [
        puzzle(100, inGroup("PLUM", 7)), // the target
        puzzle(1, inGroup("PLUM", 7)), // already there
        puzzle(2, own("OWN2")),
        puzzle(3, own("OWN3"), { solved: true }), // solved ones are collected too
        puzzle(4, tab),
        puzzle(5, null), // no sheet
        puzzle(6, tab, { on_solved_sheet: true }),
        puzzle(8, inGroup("OTHER", 9)), // in another group's file
      ],
      { file_url: "https://docs.google.com/spreadsheets/d/PLUM" },
    );
    expect(sheetsToCollect(g).map((p) => p.id)).toEqual([2, 3, 4, 8]);
  });

  it("leaves out a solved puzzle that is not in a file of its own, and another group's target", () => {
    const anchor = puzzle(9, inGroup("G1FILE", 12), {
      rounds: [{ id: 12, name: "G1", edges: ["target"], is_target_of: true }] as Puzzle["rounds"],
    });
    const g = group(
      7,
      [
        puzzle(100, inGroup("PLUM", 7)),
        puzzle(2, own("OWN2"), { solved: true }), // from its own file: it can move
        puzzle(3, tab, { solved: true }), // a solved tab of the hunt's spreadsheet cannot
        puzzle(4, inGroup("OTHER", 9), { solved: true }),
        anchor, // G1's target, in G1's file: it stays there
      ],
      { file_url: "URL" },
    );
    expect(sheetsToCollect(g).map((p) => p.id)).toEqual([2]);
  });

  it("before the group has a file, counts from its target's own file", () => {
    const g = group(7, [puzzle(100, own("OWN100")), puzzle(2, own("OWN2")), puzzle(3, own("OWN100"))]);
    expect(sheetsToCollect(g).map((p) => p.id)).toEqual([2]);
  });
});

describe("groupCanHaveFile", () => {
  it("needs a target that is in a file", () => {
    expect(groupCanHaveFile(group(7, [puzzle(100, own("OWN100"))]))).toBe(true);
    expect(groupCanHaveFile(group(7, [puzzle(100, inGroup("OTHER", 9))]))).toBe(true);
    expect(groupCanHaveFile(group(7, [puzzle(100, tab)]))).toBe(false);
    expect(groupCanHaveFile(group(7, [puzzle(2, own("OWN2"))]))).toBe(false); // no target on the board
    expect(groupCanHaveFile(group(7, [], { file_url: "URL" }))).toBe(true);
  });
});

describe("a plain group", () => {
  it("can have a file of its own wherever the hunt has a folder", () => {
    const plain = group(7, [puzzle(2, own("OWN2"))], { target_puzzle_id: 0 });
    expect(groupCanHaveFile(plain, true)).toBe(true);
    expect(groupCanHaveFile(plain, false)).toBe(false);
  });
});

describe("sheetChoicesForNewTarget", () => {
  it("lists each group's file once, named after every group in it", () => {
    const board = [
      group(7, [], { name: "Sideshow Alley", file_url: "SHARED", file_groups: ["Sideshow Alley", "Big Top"] }),
      group(8, [], { name: "Big Top", file_url: "SHARED", file_groups: ["Sideshow Alley", "Big Top"] }),
      group(9, [], { name: "Plum", file_url: "PLUMURL", file_groups: ["Plum"] }),
      group(10, [], { name: "No file" }),
      group(0, [], { name: "Unassigned Feeders", file_url: "X", bucket: "unassigned" }),
    ];
    expect(sheetChoicesForNewTarget(board)).toEqual([
      { groupId: 7, label: "In Sideshow Alley and Big Top's file" },
      { groupId: 9, label: "In Plum's file" },
    ]);
  });

  it("offers nothing when no group has a file", () => {
    expect(sheetChoicesForNewTarget([group(7, [])])).toEqual([]);
  });
});

describe("sheetsFoldCarries", () => {
  const members = [
    puzzle(100, own("OWN100")),
    puzzle(2, own("OWN2"), { solved: true }),
    puzzle(3, inGroup("OTHER", 9)),
    puzzle(4, inGroup("OTHER", 9), { solved: true }),
    puzzle(5, tab),
    puzzle(6, inGroup("DEST", 7)),
    puzzle(8, null),
  ];
  const folded = group(9, members);

  it("carries nothing into a group that has no file", () => {
    expect(sheetsFoldCarries(folded, group(7, []), true)).toEqual([]);
  });

  it("by default carries only files of their own", () => {
    const dest = group(7, [], { file_url: "URL" });
    expect(sheetsFoldCarries(folded, dest, false).map((p) => p.id)).toEqual([100, 2]);
  });

  it("when asked, also carries unsolved tabs placed elsewhere", () => {
    const dest = group(7, [], { file_url: "URL" });
    expect(sheetsFoldCarries(folded, dest, true).map((p) => p.id)).toEqual([100, 2, 3, 5]);
  });
});

describe("moveTargets", () => {
  it("is the groups the puzzle is tagged into, not one it is the target of", () => {
    const rounds = [
      { id: 7, name: "Plum", edges: ["feeds"], is_target_of: false },
      { id: 8, name: "Own", edges: ["target"], is_target_of: true },
      { id: 9, name: "Bare", edges: [], is_target_of: false },
    ] as Puzzle["rounds"];
    expect(moveTargets({ rounds }).map((r) => r.id)).toEqual([7]);
  });
});
