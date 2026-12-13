import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PuzzleTable } from "./PuzzleTable";
import { EMPTY_FILTER } from "../lib/puzzleFilter";
import type { PuzzleSort } from "../lib/puzzleSort";
import type { HuntDetail, Puzzle } from "../types";

const detail = { hunt: { uid: "h", archived: false, can_manage: false }, board: [] } as unknown as HuntDetail;

let id = 1;
const mk = (p: Partial<Puzzle>) =>
  ({
    id: id++, name: "x", solution: null, status: "unstarted", priority: null, puzzle_type: null,
    solved: false, meta_kind: null, rounds: [], mini_puzzles: [], notes: [], channel_id: null,
    ...p,
  }) as unknown as Puzzle;

const puzzles = [
  mk({ name: "banana", priority: "very high" }),
  mk({ name: "Apple" }),
  mk({ name: "cherry", status: "stuck" }),
];
// Hides cherry: sorting must order only what the filter leaves.
const filter = { ...EMPTY_FILTER, statuses: ["unstarted"] };
const noop = () => {};

const render = (sort: PuzzleSort) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <PuzzleTable
          detail={detail} badges={new Map()} puzzles={puzzles} live={{}} voice={{ channels: {}, hunts: {} }} presence={{}}
          onSolve={noop} onOpenNotes={noop} onOpenChat={noop}
          filter={filter} onFilterChange={noop} sort={sort} onSortChange={noop}
        />
      </MantineProvider>
    </QueryClientProvider>,
  ).replace(/<style[^>]*>.*?<\/style>/g, "");

describe("PuzzleTable sorting", () => {
  it("keeps the usual order without a sort", () => {
    const html = render(null);
    expect(html.indexOf(">banana<")).toBeLessThan(html.indexOf(">Apple<"));
  });

  it("orders the filtered rows by the chosen column and marks the heading", () => {
    const html = render({ column: "name", dir: "asc" });
    expect(html.indexOf(">Apple<")).toBeGreaterThan(-1);
    expect(html.indexOf(">Apple<")).toBeLessThan(html.indexOf(">banana<"));
    expect(html).not.toContain(">cherry<");
    expect(html).toMatch(/<th[^>]*aria-sort="ascending"[^>]*>(?:(?!<\/th>).)*Puzzle/);
    expect(html.match(/aria-sort="none"/g)).toHaveLength(6);
  });

  it("makes every sortable heading a button, and offers Reset sort", () => {
    const html = render({ column: "len", dir: "desc" });
    expect(html).toMatch(/<th[^>]*aria-sort="descending"[^>]*>(?:(?!<\/th>).)*Len/);
    for (const label of ["Puzzle", "Solution", "Len", "Status", "Priority", "Type"]) {
      expect(html).toMatch(new RegExp(`<button[^>]*>(?:(?!</button>).)*${label}`));
    }
    expect(html).toContain("Reset sort");
  });
});
