import { describe, expect, it } from "vitest";
import { KINDS, kindAccentVar, kindColorVar } from "./MetaBadge";

describe("kind accent colours", () => {
  it("keeps a meta's accent unchanged", () => {
    expect(kindAccentVar(KINDS.meta)).toBe("var(--mantine-color-grape-6)");
  });

  it("gives a minimeta a clearly lighter accent than a meta's", () => {
    const accent = kindAccentVar(KINDS.minimeta);
    expect(accent).toBe("var(--mantine-color-grape-2)");
    expect(accent).not.toBe(kindAccentVar(KINDS.meta));
    // The badge keeps its own (readable) shade.
    expect(kindColorVar(KINDS.minimeta.color)).toBe("var(--mantine-color-grape-4)");
  });

  it("falls back to the badge colour without an accent", () => {
    expect(kindAccentVar(KINDS.capstone)).toBe("var(--mantine-color-orange-6)");
  });
});
