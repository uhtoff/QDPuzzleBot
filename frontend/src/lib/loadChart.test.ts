import { describe, expect, it } from "vitest";
import { toPath, yMaxFor, type LoadSeries } from "./loadChart";

const s = (vals: (number | null)[]): LoadSeries => ({
  label: "x",
  points: vals.map((v, i) => [1000 + i * 60, v] as [number, number | null]),
});

describe("yMaxFor", () => {
  it("uses the limit when it is above the data", () => {
    expect(yMaxFor([s([1, 5])], 100)).toBeCloseTo(110);
  });
  it("uses the data max when above the limit", () => {
    expect(yMaxFor([s([1, 200]), s([50])], 100)).toBeCloseTo(220);
  });
  it("copes with no data and no limit", () => {
    expect(yMaxFor([], null)).toBeGreaterThan(0);
    expect(yMaxFor([s([null, 0])], null)).toBeGreaterThan(0);
  });
});

describe("toPath", () => {
  it("returns empty for an empty series", () => {
    expect(toPath([], 100, 50, 10)).toBe("");
  });
  it("maps earlier times left and higher values up", () => {
    const d = toPath([[1000, 0], [2000, 10]], 100, 50, 10);
    const nums = d.match(/-?\d+(\.\d+)?/g)!.map(Number);
    const [x1, y1, x2, y2] = nums;
    expect(x1).toBeLessThan(x2);
    expect(y1).toBeGreaterThan(y2);
    expect(d.startsWith("M")).toBe(true);
  });
  it("breaks the line at gaps", () => {
    const d = toPath([[1000, 1], [2000, null], [3000, 2]], 100, 50, 10);
    expect(d.match(/M/g)!.length).toBe(2);
  });
});
