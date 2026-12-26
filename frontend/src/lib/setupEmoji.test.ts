import { describe, expect, it } from "vitest";

import { copyStartedMessage, emojiChoices, missingEmoji, sameNames } from "./setupEmoji";

describe("copyStartedMessage", () => {
  it("names the hub and the channel the result will be posted in", () => {
    expect(copyStartedMessage("The Hub", "bot-commands")).toBe(
      "Copying emoji from The Hub. The result will be posted in #bot-commands.",
    );
  });
});

describe("missingEmoji", () => {
  it("names the pinned emoji the server no longer has, in list order", () => {
    expect(missingEmoji(["what", "solved", "QD"], ["solved", "skipped"])).toEqual(["what", "QD"]);
  });

  it("is case-sensitive, as Discord's names are", () => {
    expect(missingEmoji(["qd"], ["QD"])).toEqual(["qd"]);
  });

  it("is empty when every pinned emoji is there", () => {
    expect(missingEmoji(["solved"], ["solved", "what"])).toEqual([]);
  });
});

describe("emojiChoices", () => {
  it("offers the server's emoji, then stale pinned names once each", () => {
    expect(emojiChoices(["solved", "what"], ["gone", "solved"])).toEqual([
      "solved",
      "what",
      "gone",
    ]);
  });
});

describe("sameNames", () => {
  it("treats a different order as a change", () => {
    expect(sameNames(["a", "b"], ["b", "a"])).toBe(false);
  });

  it("treats a shorter list as a change", () => {
    expect(sameNames(["a"], ["a", "b"])).toBe(false);
  });

  it("is true for the same names in the same order", () => {
    expect(sameNames(["a", "b"], ["a", "b"])).toBe(true);
  });
});
