import { describe, it, expect, vi } from "vitest";
import { countsForPresence, presenceChannels, createPresenceSender } from "../src/lib/presence.js";
import { createRegistry } from "../src/lib/registry.js";

describe("countsForPresence", () => {
  it("counts a puzzle sheet and a puzzle page", () => {
    expect(countsForPresence({ id: 1, channel_id: "10" })).toBe(true);
    expect(countsForPresence({ id: 1, channel_id: "10", page: true })).toBe(true);
  });
  it("does not count drawers, boards, the hunt sheet or nothing", () => {
    expect(countsForPresence({ id: 1, channel_id: "10", drawer: 1 })).toBe(false);
    expect(countsForPresence({ channel_id: "99" })).toBe(false);
    expect(countsForPresence({ channel_id: "99", hunt_sheet: true })).toBe(false);
    expect(countsForPresence(undefined)).toBe(false);
  });
});

describe("presenceChannels", () => {
  it("lists one channel per puzzle, active tabs only", () => {
    const r = createRegistry();
    r.set(1, { id: 1, channel_id: "10" });
    r.set(2, { id: 1, channel_id: "10", page: true });
    r.set(3, { id: 2, channel_id: "11" });
    r.set(4, { id: 3, channel_id: "12" });
    expect(presenceChannels([3, 1, 2], r)).toEqual(["10", "11"]);
  });
});

describe("createPresenceSender", () => {
  const make = () => {
    vi.useFakeTimers();
    const send = vi.fn();
    return { send, s: createPresenceSender({ send, delayMs: 1000 }) };
  };
  it("debounces and skips an unchanged set", () => {
    const { send, s } = make();
    s.update(["10"]);
    s.update(["10"]);
    expect(send).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1000);
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({ type: "presence", channels: ["10"] });
    s.update(["10"]);
    vi.advanceTimersByTime(1000);
    expect(send).toHaveBeenCalledTimes(1);
    s.update([]);
    vi.advanceTimersByTime(1000);
    expect(send).toHaveBeenLastCalledWith({ type: "presence", channels: [] });
    vi.useRealTimers();
  });
  it("sends again at once on a new socket", () => {
    const { send, s } = make();
    s.update(["10"]);
    vi.advanceTimersByTime(1000);
    s.connected(["10"]);
    expect(send).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });
});
