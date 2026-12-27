import { describe, expect, it } from "vitest";
import type { UnregisteredTab } from "../api";
import { suggestedOwners, tabOwnerOptions } from "./UnregisteredTabsPanel";

const tab = (page: string, puzzle_id: number | null, spreadsheet_id = "S1"): UnregisteredTab => ({
  spreadsheet_id, page_id: page, title: `t${page}`, place: "the hunt's spreadsheet", url: null, puzzle_id,
});

describe("tabOwnerOptions", () => {
  it("puts the hunt first, then puzzles and minis by name, each puzzle once", () => {
    const stew = { id: 2, name: "Stew", mini_puzzles: [{ id: 3, name: "Carrot" }] };
    // A puzzle in two groups comes twice from the board.
    expect(tabOwnerOptions([stew, { id: 1, name: "broth" }, stew])).toEqual([
      { value: "hunt", label: "The hunt" },
      { value: "1", label: "broth" },
      { value: "3", label: "Carrot (mini of Stew)" },
      { value: "2", label: "Stew" },
    ]);
  });
});

describe("suggestedOwners", () => {
  it("fills in only the puzzles the chooser has, keyed by spreadsheet and tab", () => {
    const options = [{ value: "hunt" }, { value: "1" }, { value: "2" }];
    expect(suggestedOwners([tab("5", 1), tab("5", 2, "S2"), tab("6", null), tab("7", 99)], options))
      .toEqual({ "S1/5": "1", "S2/5": "2" });
  });
});
