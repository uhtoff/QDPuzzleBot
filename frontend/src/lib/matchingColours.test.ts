import { describe, expect, it } from "vitest";
import { DIVIDER, FILL_BANNER_BG, FILL_BANNER_BORDER, rowBg } from "./matchingColours";

describe("the Matching panels' colours", () => {
  it("every colour follows the colour scheme (dark mode, user 2026-12-26)", () => {
    const all = [rowBg("sel"), rowBg("target"), rowBg("remove"), FILL_BANNER_BG, FILL_BANNER_BORDER];
    for (const c of all) expect(c).toMatch(/^light-dark\(.+, .+\)$/);
    expect(DIVIDER).toBe("var(--mantine-color-default-border)");
  });
  it("light mode keeps the tints the panels always had, and the three kinds differ", () => {
    expect(rowBg("sel")).toContain("light-dark(var(--mantine-color-blue-1),");
    expect(rowBg("target")).toContain("light-dark(var(--mantine-color-green-0),");
    expect(rowBg("remove")).toContain("light-dark(var(--mantine-color-red-1),");
    expect(new Set([rowBg("sel"), rowBg("target"), rowBg("remove")]).size).toBe(3);
    expect(rowBg(null)).toBeUndefined();
  });
});
