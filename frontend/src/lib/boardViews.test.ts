import { describe, expect, it } from "vitest";
import { DEFAULT_VIEW, boardViews } from "./boardViews";

const values = (o: Parameters<typeof boardViews>[0]) => boardViews(o).map((v) => v.value);
const width = (o: Parameters<typeof boardViews>[0]) => boardViews(o).reduce((s, v) => s + v.width, 0);

const on = { canvas: true, archived: false };

describe("boardViews", () => {
  it("shows the shared views to everyone, in order", () => {
    expect(values({ canManage: false, canAdminister: false, ...on })).toEqual(["all", "board", "evidence", "canvas", "matching"]);
  });

  it("opens on All puzzles, the leftmost view", () => {
    expect(DEFAULT_VIEW).toBe("all");
    expect(values({ canManage: true, canAdminister: true, ...on })[0]).toBe(DEFAULT_VIEW);
  });

  it("leaves Canvas out when the hunt has it off, for managers too", () => {
    expect(values({ canManage: false, canAdminister: false, canvas: false, archived: false })).toEqual(["all", "board", "evidence", "matching"]);
    expect(values({ canManage: true, canAdminister: true, canvas: false, archived: false })).toEqual([
      "all", "board", "evidence", "arrange", "manage",
    ]);
    expect(width({ canManage: true, canAdminister: true, canvas: false, archived: false })).toBe(570);
  });

  it("offers Matching to solvers on a live hunt, not to organisers or on an archived hunt", () => {
    expect(values({ canManage: false, canAdminister: false, ...on })).toContain("matching");
    expect(values({ canManage: true, canAdminister: true, ...on })).not.toContain("matching");
    expect(values({ canManage: false, canAdminister: false, canvas: true, archived: true })).not.toContain("matching");
  });

  it("adds Arrange and Manage for managers, Manage alone for an admin of an archived hunt", () => {
    expect(values({ canManage: true, canAdminister: false, ...on })).toEqual([
      "all", "board", "evidence", "canvas", "arrange", "manage",
    ]);
    expect(values({ canManage: false, canAdminister: true, ...on })).toEqual(["all", "board", "evidence", "canvas", "matching", "manage"]);
  });

  // The previous hard-coded widths: 450 base, +110 Matching (solvers only), +105 Arrange, +105 Manage.
  it("keeps the desktop widths the control was tuned to", () => {
    expect(width({ canManage: false, canAdminister: false, ...on })).toBe(560);
    expect(width({ canManage: false, canAdminister: false, canvas: true, archived: true })).toBe(450);
    expect(width({ canManage: false, canAdminister: true, ...on })).toBe(665);
    expect(width({ canManage: true, canAdminister: true, ...on })).toBe(660);
  });
});
