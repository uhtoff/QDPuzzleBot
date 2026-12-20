import { describe, expect, it } from "vitest";
import { allLayerIds, selectAllState } from "./selectAll";

describe("allLayerIds", () => {
  it("is every key except the background", () => {
    expect(allLayerIds(["a", "b", "c"], "a")).toEqual(new Set(["b", "c"]));
  });
  it("with no background, is every key", () => {
    expect(allLayerIds(["a", "b", "c"], null)).toEqual(new Set(["a", "b", "c"]));
  });
  it("a list holding only the background has no layers", () => {
    expect(allLayerIds(["a"], "a")).toEqual(new Set());
  });
});

describe("selectAllState", () => {
  const keys = ["a", "b", "c"];
  it("none when no layers are ticked", () => {
    expect(selectAllState(keys, "a", new Set())).toBe("none");
  });
  it("some when part of the layers are ticked", () => {
    expect(selectAllState(keys, "a", new Set(["b"]))).toBe("some");
  });
  it("all when every layer is ticked", () => {
    expect(selectAllState(keys, "a", new Set(["b", "c"]))).toBe("all");
  });
  it("with no background, all when every key is ticked", () => {
    expect(selectAllState(keys, null, new Set(["a", "b", "c"]))).toBe("all");
  });
  it("only-background list is none, not all", () => {
    expect(selectAllState(["a"], "a", new Set())).toBe("none");
  });
});
