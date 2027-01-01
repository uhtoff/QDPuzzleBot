import { describe, expect, it } from "vitest";
import { chatGoesWarning, CONVERT_MESSAGE } from "./convertToFeeder";

describe("convert to feeder", () => {
  it("says the general chat goes, before anything has been checked", () => {
    expect(CONVERT_MESSAGE).toContain("general chat, if it has one, is deleted");
  });
  it("warns that people have posted only when they have", () => {
    const nothing = { orphan_count: 0, orphan_feeders: [] };
    expect(chatGoesWarning({ ...nothing, chat_used: true })).toMatch(/^People have posted in the group's general chat/);
    expect(chatGoesWarning({ ...nothing, chat_used: false })).toBeNull();
    expect(chatGoesWarning(undefined)).toBeNull();
  });
});
