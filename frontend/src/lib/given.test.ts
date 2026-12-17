import { describe, expect, it } from "vitest";
import { duplicates, editRepeats, givenKey, parseGiven, planAdd, withoutDuplicates } from "./given";

// The same cases and values as tests/test_given_rules.py. Length is left to the
// server; "too many" is a RangeError here where Python raises TooManyGiven.
describe("parseGiven", () => {
  it("splits lines and commas", () => {
    expect(parseGiven("ariel\nBaker, carol\n")).toEqual(["ARIEL", "BAKER", "CAROL"]);
  });
  it("copes with a messy paste", () => {
    expect(parseGiven("ariel\r\n\r\n  baker ,, carol,\n\n")).toEqual(["ARIEL", "BAKER", "CAROL"]);
  });
  it("keeps a slash as part of the answer", () => {
    expect(parseGiven("AC/DC\nB")).toEqual(["AC/DC", "B"]);
  });
  it("keeps repeats for the caller to ask about", () => {
    expect(parseGiven("ARIEL\nARIEL")).toEqual(["ARIEL", "ARIEL"]);
  });
  it("refuses more than 200 items whole", () => {
    const many = Array.from({ length: 201 }, (_, i) => `A${i}`).join("\n");
    expect(() => parseGiven(many)).toThrow(RangeError);
  });
  it("allows exactly 200", () => {
    const cap = Array.from({ length: 200 }, (_, i) => `A${i}`).join("\n");
    expect(parseGiven(cap)).toHaveLength(200);
  });
});

describe("givenKey", () => {
  it("ignores case, accents and spacing", () => {
    expect(givenKey("Café  au lait")).toBe(givenKey("CAFE AU LAIT"));
  });
  it("tells different words apart", () => {
    expect(givenKey("ARIEL")).not.toBe(givenKey("ARIELS"));
  });
});

describe("duplicates", () => {
  it("lists each offender once, as typed, against the list and within the paste", () => {
    expect(duplicates(["ARIEL"], ["BAKER", "ariel", "CAROL", "BAKER"])).toEqual(["ariel", "BAKER"]);
  });
  it("is empty for a clean paste", () => {
    expect(duplicates(["ARIEL"], ["BAKER", "CAROL"])).toEqual([]);
  });
});

describe("withoutDuplicates", () => {
  it("keeps first spellings, in order", () => {
    expect(withoutDuplicates(["ARIEL"], ["BAKER", "ARIEL", "CAROL", "BAKER"])).toEqual(["BAKER", "CAROL"]);
  });
  it("can leave nothing", () => {
    expect(withoutDuplicates(["ARIEL"], ["ARIEL"])).toEqual([]);
  });
});

describe("planAdd", () => {
  it("sends a clean paste as it is", () => {
    expect(planAdd(["ARIEL"], "baker\ncarol")).toEqual({ kind: "send", items: ["BAKER", "CAROL"] });
  });
  it("asks when the paste repeats the list or itself, naming the repeats", () => {
    expect(planAdd(["ARIEL"], "ariel\nbaker\nbaker")).toEqual({
      kind: "ask", items: ["ARIEL", "BAKER", "BAKER"], duplicates: ["ARIEL", "BAKER"],
    });
  });
  it("has nothing to do with an empty paste", () => {
    expect(planAdd(["ARIEL"], " \n,\n")).toEqual({ kind: "empty" });
  });
});

describe("editRepeats", () => {
  const list = [{ id: 1, answer: "ARIEL" }, { id: 2, answer: "BAKER" }];
  it("is true when the new text matches another given answer", () => {
    expect(editRepeats(list, 1, " baker ")).toBe(true);
  });
  it("is false for the answer's own text and for new text", () => {
    expect(editRepeats(list, 1, "Ariel")).toBe(false);
    expect(editRepeats(list, 1, "CAROL")).toBe(false);
  });
});
