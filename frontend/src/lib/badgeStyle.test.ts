import { describe, expect, it } from "vitest";
import { priorityBadgeProps, statusBadgeProps, statusColor } from "./badgeStyle";

describe("statusBadgeProps", () => {
  it("draws a state someone has to notice as a light pill in its tone's colour", () => {
    expect(statusBadgeProps("In Progress")).toEqual({ color: "yellow", variant: "light", tt: "none", fw: 600, miw: "max-content" });
    expect(statusBadgeProps("stuck")).toEqual({ color: "red", variant: "light", tt: "none", fw: 600, miw: "max-content" });
    expect(statusBadgeProps("Solved")).toEqual({ color: "green", variant: "light", tt: "none", fw: 600, miw: "max-content" });
  });
  it("draws Unstarted, where every puzzle begins, as plain grey text", () => {
    const quiet = { color: "gray", variant: "transparent", tt: "none", fw: 600, miw: "max-content", c: "dimmed" };
    expect(statusBadgeProps("Unstarted")).toEqual(quiet);
    expect(statusBadgeProps("unstarted")).toEqual(quiet);
  });
  it("keeps a missing or unknown status a pill, so its prompt reads as something to click", () => {
    expect(statusBadgeProps(null)).toEqual({ color: "blue", variant: "light", tt: "none", fw: 600, miw: "max-content" });
    expect(statusBadgeProps("On Hold")).toEqual({ color: "blue", variant: "light", tt: "none", fw: 600, miw: "max-content" });
  });
  it("agrees with statusColor", () => {
    for (const s of ["In Progress", "stuck", "Solved", "Unstarted", null]) {
      expect(statusBadgeProps(s).color).toBe(statusColor(s));
    }
  });
});

describe("priorityBadgeProps", () => {
  it("draws the default, Medium, as plain grey text", () => {
    const quiet = { color: "blue", variant: "transparent", tt: "none", fw: 600, miw: "max-content", c: "dimmed" };
    expect(priorityBadgeProps("medium")).toEqual(quiet);
    expect(priorityBadgeProps("Medium")).toEqual(quiet);
  });
  it("draws a solved puzzle's as plain grey text", () => {
    expect(priorityBadgeProps("solved")).toMatchObject({ color: "gray", variant: "transparent", c: "dimmed" });
  });
  it("draws a priority someone chose with its coloured dot", () => {
    expect(priorityBadgeProps("high")).toEqual({ color: "red", variant: "dot", tt: "none", fw: 600, miw: "max-content" });
    expect(priorityBadgeProps("low")).toEqual({ color: "gray", variant: "dot", tt: "none", fw: 600, miw: "max-content" });
    expect(priorityBadgeProps("very high").variant).toBe("dot");
  });
  it("keeps a missing priority a dot badge, so its prompt reads as something to click", () => {
    expect(priorityBadgeProps(null).variant).toBe("dot");
  });
});
