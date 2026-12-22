import { describe, expect, it } from "vitest";
import { applyPresenceEvent, presenceClaim, puzzlePresenceCount } from "./presence";
import type { ActivityEvent } from "../types";

const ev = (o: Partial<ActivityEvent>) => o as ActivityEvent;

describe("applyPresenceEvent", () => {
  it("records the count by text channel id", () => {
    expect(applyPresenceEvent({}, ev({ type: "presence", channel_id: "10", presence_count: 2 }))).toEqual({ "10": 2 });
  });
  it("keeps other channels and overwrites the same one", () => {
    const next = applyPresenceEvent({ "10": 2, "11": 1 }, ev({ type: "presence", channel_id: "10", presence_count: 0 }));
    expect(next).toEqual({ "10": 0, "11": 1 });
  });
  it("ignores other event types, returning the same object", () => {
    const s = {};
    expect(applyPresenceEvent(s, ev({ type: "voice", channel_id: "10", voice_count: 2 }))).toBe(s);
  });
  it("ignores a presence event without a channel or a numeric count", () => {
    const s = {};
    expect(applyPresenceEvent(s, ev({ type: "presence", presence_count: 2 }))).toBe(s);
    expect(applyPresenceEvent(s, ev({ type: "presence", channel_id: "10" }))).toBe(s);
  });
  it("returns the same object when the value is unchanged", () => {
    const s = { "10": 2 };
    expect(applyPresenceEvent(s, ev({ type: "presence", channel_id: "10", presence_count: 2 }))).toBe(s);
  });
  it("forgets live counts on ready, so the payload wins again", () => {
    const next = applyPresenceEvent({ "10": 1 }, ev({ type: "ready" }));
    expect(next).toEqual({});
    expect(puzzlePresenceCount({ channel_id: "10", presence_count: 0 }, next)).toBe(0);
  });
  it("forgets live counts on resync, so the payload wins again", () => {
    const next = applyPresenceEvent({ "10": 1 }, ev({ type: "resync" }));
    expect(next).toEqual({});
    expect(puzzlePresenceCount({ channel_id: "10", presence_count: 0 }, next)).toBe(0);
  });
});

describe("puzzlePresenceCount", () => {
  it("live value wins over the payload", () => {
    expect(puzzlePresenceCount({ channel_id: "10", presence_count: 1 }, { "10": 3 })).toBe(3);
  });
  it("falls back to the payload", () => {
    expect(puzzlePresenceCount({ channel_id: "10", presence_count: 1 }, {})).toBe(1);
    expect(puzzlePresenceCount({ channel_id: null, presence_count: 1 }, { "10": 3 })).toBe(1);
  });
  it("a live 0 beats a payload 2", () => {
    expect(puzzlePresenceCount({ channel_id: "10", presence_count: 2 }, { "10": 0 })).toBe(0);
  });
});

describe("presenceClaim", () => {
  it("claims the drawer's channel while visible", () => {
    expect(presenceClaim({ visible: true, drawerChannelId: "111" })).toEqual(["111"]);
  });
  it("claims nothing while hidden", () => {
    expect(presenceClaim({ visible: false, drawerChannelId: "111", markupChannelId: "222" })).toEqual([]);
  });
  it("claims nothing for a puzzle without a text channel, or with nothing open", () => {
    expect(presenceClaim({ visible: true, drawerChannelId: null })).toEqual([]);
    expect(presenceClaim({ visible: true, drawerChannelId: undefined })).toEqual([]);
  });
  it("counts the drawer and a mark-up on the same puzzle once", () => {
    expect(presenceClaim({ visible: true, drawerChannelId: "111", markupChannelId: "111" })).toEqual(["111"]);
  });
  it("claims both when they differ", () => {
    expect(presenceClaim({ visible: true, drawerChannelId: "111", markupChannelId: "222" })).toEqual(["111", "222"]);
  });
});
