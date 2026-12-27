import { describe, expect, it } from "vitest";
import { parseStoredView } from "./viewStorage";

describe("stored board view", () => {
  it("keeps a view that exists", () => {
    expect(parseStoredView("board")).toBe("board");
    expect(parseStoredView("evidence")).toBe("evidence");
  });

  it("is All puzzles for a hunt never opened here, or an unknown view", () => {
    expect(parseStoredView(null)).toBe("all");
    expect(parseStoredView("timeline")).toBe("all");
  });
});
