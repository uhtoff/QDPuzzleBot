import { describe, expect, it, vi } from "vitest";
import { rowActivate } from "./rowActivate";

function key(k: string, onSelf = true) {
  const el = {};
  return {
    key: k,
    target: el,
    currentTarget: onSelf ? el : {},
    preventDefault: vi.fn(),
  };
}

describe("rowActivate", () => {
  it("makes the row focusable as a button", () => {
    const p = rowActivate(() => {});
    expect(p.tabIndex).toBe(0);
    expect(p.role).toBe("button");
  });

  it("Enter and Space do what a click does", () => {
    for (const k of ["Enter", " "]) {
      const fn = vi.fn();
      const e = key(k);
      rowActivate(fn).onKeyDown(e as never);
      expect(fn).toHaveBeenCalledTimes(1);
      expect(e.preventDefault).toHaveBeenCalled();
    }
  });

  it("ignores other keys", () => {
    const fn = vi.fn();
    rowActivate(fn).onKeyDown(key("a") as never);
    rowActivate(fn).onKeyDown(key("Tab") as never);
    expect(fn).not.toHaveBeenCalled();
  });

  it("ignores keys pressed in a control inside the row", () => {
    const fn = vi.fn();
    const e = key("Enter", false);
    rowActivate(fn).onKeyDown(e as never);
    expect(fn).not.toHaveBeenCalled();
    expect(e.preventDefault).not.toHaveBeenCalled();
  });
});
