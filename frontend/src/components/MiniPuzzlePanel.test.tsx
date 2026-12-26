import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MiniPuzzlePanel } from "./MiniPuzzlePanel";
import type { MiniPuzzle } from "../types";

const wrap = (el: React.ReactElement) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>{el}</MantineProvider>
    </QueryClientProvider>,
  ).replace(/<style[^>]*>.*?<\/style>/g, "");

const minis = [
  { id: 1, name: "First Mini", solved: false, solution: null, notes: [] },
  { id: 2, name: "Second Mini", solved: true, solution: "ANSWER", notes: ["a", "b"] },
] as unknown as MiniPuzzle[];
const open = () => {};

// Point 5 (user, 2026-12-11): a child's row is number, name, answer, a solve
// button and the drawer button. The tests this file held for the row's rename
// pencil (and withoutFailedName, its helper) went with the pencil: a child is
// renamed, and deleted, from the ordinary drawer.
describe("MiniPuzzlePanel row", () => {
  it("has no rename, delete or answer box of its own, for an organiser either", () => {
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" onOpen={open} />);
    expect(html).not.toContain("Rename mini-puzzle");
    expect(html).not.toContain("Delete mini-puzzle");
    expect(html).not.toContain("Answer…");
  });
  it("takes its background and border from the colour scheme, not a fixed light grey", () => {
    // Dark mode (user, 2026-12-26): the panel was a near-white band with pale text on it.
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" onOpen={open} />);
    expect(html).toContain("light-dark(var(--mantine-color-gray-0), var(--mantine-color-dark-6))");
    expect(html).toContain("light-dark(var(--mantine-color-gray-3), var(--mantine-color-dark-4))");
    expect(html).not.toMatch(/(background|border-top)[^;"]*:\s*[^;"]*var\(--mantine-color-gray-[0-9]\)\s*[;"]/);
  });
  it("numbers each child and shows a solved one's answer", () => {
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" onOpen={open} />);
    expect(html.indexOf("1.")).toBeLessThan(html.indexOf("First Mini"));
    expect(html.indexOf("First Mini")).toBeLessThan(html.indexOf("2."));
    expect(html.match(/ANSWER/g)).toHaveLength(1);
  });
  it("offers Solve on an unsolved child and Unsolve on a solved one, as an ordinary row does", () => {
    // Was: "offers to change the answer of a solved mini only" (one
    // "Change answer or unsolve" control). Same count, now the ordinary
    // row's Unsolve button, beside a Solve button on the unsolved child.
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" onOpen={open} />);
    expect(html.match(/aria-label="Solve"/g)).toHaveLength(1);
    expect(html.match(/aria-label="Unsolve"/g)).toHaveLength(1);
    expect(html.indexOf('aria-label="Solve"')).toBeLessThan(html.indexOf('aria-label="Unsolve"'));
  });
  it("offers the drawer from the name and from a Notes button on every child", () => {
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" onOpen={open} />);
    expect(html.match(/aria-label="Notes"/g)).toHaveLength(2);
    expect(html).toMatch(/<button[^>]*>First Mini<\/button>/);
    expect(html).toMatch(/<button[^>]*>Second Mini<\/button>/);
  });
});
