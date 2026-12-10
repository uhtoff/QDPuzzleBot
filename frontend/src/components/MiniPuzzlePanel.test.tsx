import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MiniPuzzlePanel, withoutFailedName } from "./MiniPuzzlePanel";
import type { MiniPuzzle } from "../types";

const wrap = (el: React.ReactElement) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>{el}</MantineProvider>
    </QueryClientProvider>,
  ).replace(/<style[^>]*>.*?<\/style>/g, "");

const minis = [
  { id: 1, name: "First Mini", solved: false, solution: null },
  { id: 2, name: "Second Mini", solved: true, solution: "ANSWER" },
] as unknown as MiniPuzzle[];

describe("MiniPuzzlePanel rename", () => {
  it("offers a rename control on every mini to organisers", () => {
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" canManage />);
    expect(html.match(/aria-label="Rename mini-puzzle"/g)).toHaveLength(2);
  });
  it("offers none to solvers, who the server would refuse", () => {
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" />);
    expect(html).not.toContain("Rename mini-puzzle");
    expect(html).toContain("First Mini");
  });
});

describe("MiniPuzzlePanel answers", () => {
  it("offers to change the answer of a solved mini only, to anyone", () => {
    const html = wrap(<MiniPuzzlePanel parentId={9} minis={minis} uid="h" />);
    expect(html.match(/aria-label="Change answer or unsolve"/g)).toHaveLength(1);
  });
});

describe("withoutFailedName", () => {
  it("drops the failed mini's pending name and keeps the others", () => {
    expect(withoutFailedName({ 1: "A2", 2: "B2" }, 1, "A2")).toEqual({ 2: "B2" });
  });
  it("keeps a newer rename of the same mini", () => {
    const pending = { 1: "A3" };
    expect(withoutFailedName(pending, 1, "A2")).toBe(pending);
  });
});
