import { describe, it, expect } from "vitest";
import { headLinks } from "../src/lib/headLinks.js";

const P = {
  sheet_url: "https://docs.google.com/spreadsheets/d/S/edit#gid=1",
  discord_url: "https://discord.com/channels/1/2",
  page_url: "https://hunt.example/puzzle/cube",
};

const REF = "https://docs.google.com/spreadsheets/d/H/edit#gid=9";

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
    const paths = headLinks({ ...P, hunt_sheet_url: REF }).map((l) => l.paths.join());
    expect(new Set(paths).size).toBe(4);
  });
  it("the hunt's Reference sheet comes last, on every chat of a hunt that has one", () => {
    expect(headLinks({ ...P, hunt_sheet_url: REF }).map((l) => l.kind)).toEqual(["sheet", "discord", "page", "hunt_sheet"]);
    expect(headLinks({ hunt_chat: true, hunt_sheet_url: REF })).toMatchObject([{ kind: "hunt_sheet", url: REF, label: "Reference sheet" }]);
    expect(headLinks({ ...P, hunt_sheet_url: null }).map((l) => l.kind)).not.toContain("hunt_sheet");
  });
  it("a group's own chat links to the group's page", () => {
    expect(headLinks({ page_url: P.page_url, group_chat: true })[0].label).toBe("Group page");
    expect(headLinks({ page_url: P.page_url, group_id: 4 })[0].label).toBe("Puzzle page"); // its target's chat
  });
});
