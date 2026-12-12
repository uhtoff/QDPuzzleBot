import { describe, expect, it } from "vitest";
import { parseStoredSort, serialiseSort } from "./sortStorage";

describe("stored puzzle sort", () => {
  it("round-trips a chosen column and direction", () => {
    expect(parseStoredSort(serialiseSort({ column: "status", dir: "desc" }))).toEqual({ column: "status", dir: "desc" });
    expect(parseStoredSort(serialiseSort({ column: "len", dir: "asc" }))).toEqual({ column: "len", dir: "asc" });
  });

  it("round-trips the usual order", () => {
    expect(parseStoredSort(serialiseSort(null))).toBeNull();
  });

  it("treats missing, damaged or unknown values as the usual order", () => {
    expect(parseStoredSort(null)).toBeNull();
    expect(parseStoredSort("{not json")).toBeNull();
    expect(parseStoredSort("42")).toBeNull();
    expect(parseStoredSort('{"column":"colour","dir":"asc"}')).toBeNull();
    expect(parseStoredSort('{"column":"name","dir":"up"}')).toBeNull();
  });
});
