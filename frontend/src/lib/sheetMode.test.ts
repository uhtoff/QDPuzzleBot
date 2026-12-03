import { describe, expect, it } from "vitest";
import { canSwitchSheetMode } from "./sheetMode";

describe("canSwitchSheetMode", () => {
  it("allows the switch only on a hunt with nothing in it", () => {
    expect(canSwitchSheetMode(0, 0)).toBe(true);
  });
  it("is locked by a puzzle", () => {
    expect(canSwitchSheetMode(1, 0)).toBe(false);
  });
  // The server refuses once any group exists, puzzles or not: the button used
  // to stay on such a hunt and fail when pressed.
  it("is locked by a group that has no puzzles yet", () => {
    expect(canSwitchSheetMode(0, 1)).toBe(false);
  });
});
