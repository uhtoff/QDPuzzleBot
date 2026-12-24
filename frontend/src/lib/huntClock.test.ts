import { describe, expect, it } from "vitest";
import { formatRemaining, huntClock } from "./huntClock";

const START = 1_800_000_000; // Unix seconds
const END = START + 2 * 86400;
const ms = (seconds: number) => seconds * 1000;

describe("huntClock", () => {
  it("counts down to the start until the hunt has started, even with an end set", () => {
    expect(huntClock(START, END, ms(START) - 90_000)).toEqual({ kind: "starts", at: START, remainingMs: 90_000 });
  });
  it("counts down to the end from the moment the hunt starts", () => {
    expect(huntClock(START, END, ms(START))).toEqual({ kind: "ends", at: END, remainingMs: ms(END - START) });
    expect(huntClock(START, END, ms(END) - 1)).toEqual({ kind: "ends", at: END, remainingMs: 1 });
  });
  it("says the hunt has ended from the end time on", () => {
    expect(huntClock(START, END, ms(END))).toEqual({ kind: "ended", at: END });
    expect(huntClock(START, END, ms(END) + 5000)).toEqual({ kind: "ended", at: END });
  });
  it("treats a start of 0 or null as not set", () => {
    expect(huntClock(0, END, ms(START) - 90_000).kind).toBe("ends");
    expect(huntClock(null, END, ms(START) - 90_000).kind).toBe("ends");
  });
  it("has nothing to count down to once a hunt with no end date has started", () => {
    expect(huntClock(START, null, ms(START) + 1)).toEqual({ kind: "open" });
    expect(huntClock(null, null, 0)).toEqual({ kind: "open" });
    // Not yet started, it still counts down to the start.
    expect(huntClock(START, null, ms(START) - 1).kind).toBe("starts");
  });
});

describe("formatRemaining", () => {
  const MIN = 60_000, HOUR = 60 * MIN, DAY = 24 * HOUR;
  it("gives the two largest units, rounded down", () => {
    expect(formatRemaining(DAY + 18 * HOUR + 30 * MIN)).toBe("1d 18h");
    expect(formatRemaining(3 * HOUR + 20 * MIN + 59_000)).toBe("3h 20m");
    expect(formatRemaining(23 * HOUR + 59 * MIN)).toBe("23h 59m");
    expect(formatRemaining(12 * MIN)).toBe("12m");
  });
  it("leaves out a unit that is zero", () => {
    expect(formatRemaining(2 * DAY + 5 * MIN)).toBe("2d");
    expect(formatRemaining(HOUR)).toBe("1h");
  });
  it("says so when less than a minute is left", () => {
    expect(formatRemaining(59_999)).toBe("under a minute");
    expect(formatRemaining(MIN)).toBe("1m");
  });
});
