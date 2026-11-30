import { describe, expect, it } from "vitest";
import { formatTick, formatValue, timeTicks, toPath, yMaxFor, type LoadSeries } from "./loadChart";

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

describe("timeTicks", () => {
  it("spreads count ticks evenly, ascending, endpoints included", () => {
    expect(timeTicks(1000, 1400, 5)).toEqual([1000, 1100, 1200, 1300, 1400]);
  });
  it("works for a different range and count", () => {
    expect(timeTicks(0, 90, 4)).toEqual([0, 30, 60, 90]);
  });
  it("degenerates to one tick for an empty span", () => {
    expect(timeTicks(5, 5, 4)).toEqual([5]);
  });
});

describe("formatTick", () => {
  const t = new Date(2026, 10, 30, 9, 5).getTime() / 1000; // local 30 Nov 2026 09:05
  it("is HH:MM for spans up to 24h", () => {
    expect(formatTick(t, 3600)).toBe("09:05");
    expect(formatTick(t, 86400)).toBe("09:05");
  });
  it("is D Mon for longer spans", () => {
    expect(formatTick(t, 7 * 86400)).toBe("30 Nov");
    expect(formatTick(t, 30 * 86400)).toBe("30 Nov");
  });
});

describe("formatValue", () => {
  it("drops a trailing .0 for 10-99 but keeps real decimals", () => {
    expect(formatValue(10, "x")).toBe("10");
    expect(formatValue(12.5, "x")).toBe("12.5");
    expect(formatValue(50, "x")).toBe("50");
  });
  it("keeps the other ranges", () => {
    expect(formatValue(150, "x")).toBe("150");
    expect(formatValue(2.5, "x")).toBe("2.5");
    expect(formatValue(0, "x")).toBe("0");
  });
  it("formats bytes", () => {
    expect(formatValue(1536, "bytes")).toBe("1.5 KB");
    expect(formatValue(2048, "bytes")).toBe("2 KB");
  });
});
