// Sorting by name skips a leading "The", "A" or "An" (user, 2026-12-16), as a
// library shelves books. The name shown never changes; only its place does.
import { describe, expect, it } from "vitest";
import { compareNames } from "./nameSort";

const sorted = (names: string[]) => [...names].sort(compareNames);

describe("compareNames", () => {
  it("files The Withered Lover under W, between Wheel and Wyvern", () => {
    expect(sorted(["Wyvern", "The Withered Lover", "Wheel", "Torso"]))
      .toEqual(["Torso", "Wheel", "The Withered Lover", "Wyvern"]);
  });
  it("skips A and An as well", () => {
    expect(sorted(["Zebra", "A Torso", "An Hour", "Ghost"]))
      .toEqual(["Ghost", "An Hour", "A Torso", "Zebra"]);
  });
  it("leaves words that only begin with those letters alone", () => {
    expect(sorted(["Theatre", "Anvil", "Atlas", "Bell"]))
      .toEqual(["Anvil", "Atlas", "Bell", "Theatre"]);
  });
  it("ignores case, including in the skipped word", () => {
    expect(sorted(["the hammer", "Great Child", "THE TORSO"]))
      .toEqual(["Great Child", "the hammer", "THE TORSO"]);
  });
  it("keeps a name that is only the word itself", () => {
    expect(sorted(["Zoo", "The", "Bell"])).toEqual(["Bell", "The", "Zoo"]);
  });
  it("puts a name with The next to the same name without it, in a fixed order", () => {
    expect(sorted(["The Hammer", "Hammer", "Harp"])).toEqual(["Hammer", "The Hammer", "Harp"]);
    expect(sorted(["Hammer", "The Hammer", "Harp"])).toEqual(["Hammer", "The Hammer", "Harp"]);
  });
  it("still sorts numbers in a name by value", () => {
    expect(sorted(["The Day 10", "Day 2"])).toEqual(["Day 2", "The Day 10"]);
  });
});
