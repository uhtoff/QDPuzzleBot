import { describe, expect, it } from "vitest";
import { shortDateTime } from "./when";

describe("shortDateTime", () => {
  const at = (h: number, m: number, s: number) => new Date(2026, 11, 3, h, m, s);
  it("shows a time to the minute, with no seconds", () => {
    const out = shortDateTime(at(21, 5, 47));
    expect(out).toContain("05");
    expect(out).not.toContain("47");
    // Two moments in the same minute read the same; a minute apart, they differ.
    expect(shortDateTime(at(21, 5, 1))).toBe(out);
    expect(shortDateTime(at(21, 6, 47))).not.toBe(out);
  });
  it("takes a Date, a timestamp in milliseconds or an ISO string alike", () => {
    const d = at(9, 30, 0);
    expect(shortDateTime(d.getTime())).toBe(shortDateTime(d));
    expect(shortDateTime(d.toISOString())).toBe(shortDateTime(d));
  });
});
