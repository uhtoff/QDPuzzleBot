import { describe, expect, it } from "vitest";
import { minisRow } from "./minisRow";

const base = { isMini: false, minis: [{ solved: true }, { solved: false }], canManage: true, editable: true };

describe("minisRow (the puzzle drawer's Minis row)", () => {
  it("is absent in a mini's own drawer", () => {
    expect(minisRow({ ...base, isMini: true })).toBeNull();
  });
  it("says how many minis are solved", () => {
    const five = [true, true, false, false, false].map((solved) => ({ solved }));
    expect(minisRow({ ...base, minis: five })?.summary).toBe("2 of 5 solved");
    expect(minisRow({ ...base, minis: [{ solved: false }, { solved: true }] })?.summary).toBe("1 of 2 solved");
  });
  it("says No minis when there are none, and offers no delete", () => {
    const row = minisRow({ ...base, minis: [] });
    expect(row?.summary).toBe("No minis");
    expect(row?.canAdd).toBe(true);
    expect(row?.canDeleteAll).toBe(false);
  });
  it("offers Delete all minis to an organiser when there are minis", () => {
    expect(minisRow(base)?.canDeleteAll).toBe(true);
  });
  it("never offers Delete all minis to a non-organiser, but still offers Add mini", () => {
    const row = minisRow({ ...base, canManage: false });
    expect(row?.canDeleteAll).toBe(false);
    expect(row?.canAdd).toBe(true);
  });
  it("offers nothing to change in an archived hunt, but still shows the count", () => {
    const row = minisRow({ ...base, editable: false });
    expect(row?.summary).toBe("1 of 2 solved");
    expect(row?.canAdd).toBe(false);
    expect(row?.canDeleteAll).toBe(false);
  });
});
