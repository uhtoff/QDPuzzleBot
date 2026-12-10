import { describe, it, expect } from "vitest";
import { headLinks } from "../src/lib/headLinks.js";

const P = {
  sheet_url: "https://docs.google.com/spreadsheets/d/S/edit#gid=1",
  discord_url: "https://discord.com/channels/1/2",
  page_url: "https://hunt.example/puzzle/cube",
};

describe("headLinks", () => {
  it("all three, sheet then Discord then page, each with its own url", () => {
    expect(headLinks(P).map((l) => [l.kind, l.url])).toEqual([
      ["sheet", P.sheet_url],
      ["discord", P.discord_url],
      ["page", P.page_url],
    ]);
  });
  it("leaves out the links a puzzle lacks (general chat: Discord only)", () => {
    expect(headLinks({ ...P, sheet_url: null, page_url: null }).map((l) => l.kind)).toEqual(["discord"]);
    expect(headLinks({ ...P, discord_url: undefined }).map((l) => l.kind)).toEqual(["sheet", "page"]);
  });
  it("only web links, and none without a puzzle", () => {
    expect(headLinks({ ...P, page_url: "javascript:alert(1)" }).map((l) => l.kind)).toEqual(["sheet", "discord"]);
    expect(headLinks(null)).toEqual([]);
  });
  it("each kind has its own icon", () => {
    const paths = headLinks(P).map((l) => l.paths.join());
    expect(new Set(paths).size).toBe(3);
  });
});
