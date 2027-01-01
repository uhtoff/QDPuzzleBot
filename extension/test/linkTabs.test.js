import { describe, it, expect } from "vitest";
import { pickLinkTab } from "../src/lib/linkTabs.js";

const SHEET = "https://docs.google.com/spreadsheets/d/S1/edit#gid=5";
const tab = (id, url, windowId = 1) => ({ id, url, windowId });
const active = tab(1, "https://hunt.example/puzzle/cube");

describe("pickLinkTab: sheet", () => {
  it("focuses the tab on the same spreadsheet and gid, not one on another gid", () => {
    const tabs = [active, tab(2, "https://docs.google.com/spreadsheets/d/S1/edit#gid=9"), tab(3, "https://docs.google.com/spreadsheets/d/S1/edit?gid=5#gid=5")];
    expect(pickLinkTab("sheet", SHEET, tabs, active)).toEqual({ action: "focus", tab: tabs[2] });
  });
  it("another spreadsheet, or only another gid: a new tab", () => {
    const tabs = [active, tab(2, "https://docs.google.com/spreadsheets/d/S2/edit#gid=5"), tab(3, "https://docs.google.com/spreadsheets/d/S1/edit#gid=9")];
    expect(pickLinkTab("sheet", SHEET, tabs, active)).toEqual({ action: "create" });
  });
  it("files mode (no gid): any tab of that spreadsheet", () => {
    const tabs = [active, tab(2, "https://docs.google.com/spreadsheets/d/S1/edit#gid=0")];
    expect(pickLinkTab("sheet", "https://docs.google.com/spreadsheets/d/S1/edit", tabs, active)).toEqual({ action: "focus", tab: tabs[1] });
  });
  it("already on it: stay", () => {
    const here = tab(1, SHEET);
    expect(pickLinkTab("sheet", SHEET, [here, tab(2, SHEET)], here)).toEqual({ action: "stay" });
  });
  it("prefers the panel's window", () => {
    const far = tab(2, SHEET, 2);
    const near = tab(3, SHEET, 1);
    expect(pickLinkTab("sheet", SHEET, [far, near, active], active).tab).toBe(near);
  });
});

describe("pickLinkTab: discord", () => {
  const CH = "https://discord.com/channels/1/22";
  it("focuses a tab on that channel over steering another Discord tab", () => {
    const tabs = [active, tab(2, "https://discord.com/channels/1/33"), tab(3, CH + "/")];
    expect(pickLinkTab("discord", CH, tabs, active)).toEqual({ action: "focus", tab: tabs[2] });
  });
  it("steers a Discord tab on another channel", () => {
    const tabs = [active, tab(2, "https://discord.com/login"), tab(3, "https://discord.com/channels/@me")];
    expect(pickLinkTab("discord", CH, tabs, active)).toEqual({ action: "navigate", tab: tabs[2] });
  });
  it("no readable Discord tab (no permission: url undefined): a new tab", () => {
    expect(pickLinkTab("discord", CH, [active, { id: 2, windowId: 1 }], active)).toEqual({ action: "create" });
  });
  it("a channel id that only starts the same is another channel", () => {
    const tabs = [active, tab(2, CH + "3")];
    expect(pickLinkTab("discord", CH, tabs, active)).toEqual({ action: "navigate", tab: tabs[1] });
  });
});

describe("pickLinkTab: the hunt's Reference sheet", () => {
  const url = "https://docs.google.com/spreadsheets/d/H/edit#gid=9";
  const on = (id, gid) => ({ id, windowId: 1, url: `https://docs.google.com/spreadsheets/d/H/edit?gid=${gid}#gid=${gid}` });
  it("goes to the tab on it, never to a puzzle's tab of the same spreadsheet", () => {
    expect(pickLinkTab("hunt_sheet", url, [on(1, 7), on(2, 9)], on(1, 7))).toEqual({ action: "focus", tab: on(2, 9) });
    expect(pickLinkTab("hunt_sheet", url, [on(1, 7)], on(1, 7))).toEqual({ action: "create" });
    expect(pickLinkTab("hunt_sheet", url, [on(2, 9)], on(2, 9))).toEqual({ action: "stay" });
  });
});
