import { describe, expect, it } from "vitest";
import { DIVIDER, FILL_BANNER_BG, FILL_BANNER_BORDER, ROW_LINE, rowBg } from "./matchingColours";

describe("the Matching panels' colours", () => {
  it("every colour follows the colour scheme (dark mode, user 2026-12-26)", () => {
    const all = [rowBg("sel"), rowBg("target"), rowBg("remove"), FILL_BANNER_BG, FILL_BANNER_BORDER,
      DIVIDER, ROW_LINE];
    for (const c of all) expect(c).toMatch(/^light-dark\(.+, .+\)$/);
    // Light mode keeps the two greys the panels always drew their lines in.
    expect(DIVIDER).toContain("light-dark(var(--mantine-color-gray-3),");
    expect(ROW_LINE).toContain("light-dark(var(--mantine-color-gray-2),");
  });
  it("light mode keeps the tints the panels always had, and the three kinds differ", () => {
    expect(rowBg("sel")).toContain("light-dark(var(--mantine-color-blue-1),");
    expect(rowBg("target")).toContain("light-dark(var(--mantine-color-green-0),");
    expect(rowBg("remove")).toContain("light-dark(var(--mantine-color-red-1),");
    expect(new Set([rowBg("sel"), rowBg("target"), rowBg("remove")]).size).toBe(3);
    expect(rowBg(null)).toBeUndefined();
  });
});
