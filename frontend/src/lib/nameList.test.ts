import { describe, expect, it } from "vitest";
import { MAX_NAMES, alreadyThere, createEach, createLabel, listSummary, nameKeyAction, parseNameLines, planList } from "./nameList";

describe("parseNameLines", () => {
  it("keeps the typed order, trims, and drops blank lines", () => {
    expect(parseNameLines("Gamma\n  Alpha  \n\nBeta\r\n")).toEqual({
      names: ["Gamma", "Alpha", "Beta"], repeats: [],
    });
  });

  it("never splits on a comma: a line is one name", () => {
    expect(parseNameLines("Hello, World\nSalt, Pepper").names).toEqual(["Hello, World", "Salt, Pepper"]);
  });

  it("keeps a repeat once, in its first spelling, and reports it once", () => {
    expect(parseNameLines("Alpha\nBeta\nalpha\nALPHA\nBETA")).toEqual({
      names: ["Alpha", "Beta"], repeats: ["Alpha", "Beta"],
    });
  });

  it("collapses inner spaces", () => {
    expect(parseNameLines("The   Big  One").names).toEqual(["The Big One"]);
  });

  it("has a cap that matches the bot's", () => {
    expect(MAX_NAMES).toBe(20);
  });
});

describe("alreadyThere", () => {
  it("finds the names that exist, ignoring case, in the typed order", () => {
    expect(alreadyThere(["Gamma", "alpha", "Beta"], ["Alpha", "GAMMA"])).toEqual(["Gamma", "alpha"]);
    expect(alreadyThere(["Gamma"], [])).toEqual([]);
  });
});

describe("createEach", () => {
  it("creates one after another, in order, never two at once", async () => {
    const log: string[] = [];
    let running = 0;
    let most = 0;
    const result = await createEach(["B", "A", "C"], async (name) => {
      running += 1;
      most = Math.max(most, running);
      log.push(`start ${name}`);
      await Promise.resolve();
      log.push(`end ${name}`);
      running -= 1;
    });
    expect(log).toEqual(["start B", "end B", "start A", "end A", "start C", "end C"]);
    expect(most).toBe(1);
    expect(result).toEqual({ made: ["B", "A", "C"], missed: [] });
  });

  it("carries on past a failure and keeps its reason", async () => {
    const tried: string[] = [];
    const result = await createEach(["A", "B", "C"], async (name) => {
      tried.push(name);
      if (name === "B") throw new Error("already exists");
    });
    expect(tried).toEqual(["A", "B", "C"]);
    expect(result).toEqual({ made: ["A", "C"], missed: [{ name: "B", reason: "already exists" }] });
  });
});

describe("listSummary", () => {
  it("is green and brief when everything was made", () => {
    expect(listSummary("puzzle", { made: ["A", "B"], missed: [] })).toEqual({
      message: "Created 2 puzzles: A, B.", color: "green", autoClose: 5000,
    });
    expect(listSummary("mini", { made: ["A"], missed: [] }).message).toBe("Created 1 mini: A.");
  });

  it("is yellow, and stays up longer, when something was not made", () => {
    expect(listSummary("group", { made: ["A"], missed: [{ name: "B", reason: "already exists" }] })).toEqual({
      message: "Created 1 group: A. Not created: B (already exists).", color: "yellow", autoClose: 20000,
    });
    expect(listSummary("group", { made: [], missed: [] })).toEqual({
      message: "Nothing was created.", color: "yellow", autoClose: 20000,
    });
  });
});

describe("createLabel", () => {
  it("says how many only for a list", () => {
    expect(createLabel("puzzle", 1, false)).toBe("Create");
    expect(createLabel("puzzle", 3, true)).toBe("Create 3 puzzles");
    expect(createLabel("group", 1, true)).toBe("Create 1 group");
  });
});

describe("planList", () => {
  it("leaves out what exists and says so", () => {
    const plan = planList("Alpha\nBeta\nGamma", ["beta"]);
    expect(plan.wanted).toEqual(["Alpha", "Gamma"]);
    expect(plan.skipped).toEqual(["Beta"]);
    expect(plan.notes).toEqual(["Already exists, will be skipped: Beta."]);
    expect(plan.tooMany).toBe(false);
  });

  it("has nothing to say about a clean list", () => {
    expect(planList("Alpha\nBeta").notes).toEqual([]);
  });

  it("notes a repeat", () => {
    expect(planList("Alpha\nalpha\nBeta").notes).toEqual(["Listed twice, kept once: Alpha."]);
  });

  it("is too many only over the cap", () => {
    const lines = (n: number) => Array.from({ length: n }, (_, i) => `P${i}`).join("\n");
    expect(planList(lines(MAX_NAMES)).tooMany).toBe(false);
    const over = planList(lines(MAX_NAMES + 1));
    expect(over.tooMany).toBe(true);
    expect(over.notes[0]).toBe(`That is ${MAX_NAMES + 1} names; at most ${MAX_NAMES} can be made at once.`);
  });
});

describe("nameKeyAction", () => {
  const key = (over: Partial<{ key: string; shiftKey: boolean; ctrlKey: boolean; metaKey: boolean }> = {}) =>
    ({ key: "Enter", shiftKey: false, ctrlKey: false, metaKey: false, ...over });

  it("in the one-line box: Enter creates, Shift+Enter opens the several box", () => {
    expect(nameKeyAction(key(), false)).toBe("submit");
    expect(nameKeyAction(key({ shiftKey: true }), false)).toBe("several");
  });

  it("in the several box: Enter and Shift+Enter are new lines", () => {
    expect(nameKeyAction(key(), true)).toBeNull();
    expect(nameKeyAction(key({ shiftKey: true }), true)).toBeNull();
  });

  it("Ctrl+Enter and Cmd+Enter create from either box", () => {
    for (const several of [false, true]) {
      expect(nameKeyAction(key({ ctrlKey: true }), several)).toBe("submit");
      expect(nameKeyAction(key({ metaKey: true }), several)).toBe("submit");
    }
  });

  it("ignores every other key", () => {
    expect(nameKeyAction(key({ key: "a", shiftKey: true }), false)).toBeNull();
  });
});
