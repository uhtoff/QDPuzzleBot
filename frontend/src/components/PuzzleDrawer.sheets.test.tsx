import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { HuntDetail, Puzzle } from "../types";
import type { LiveVoice } from "../lib/voice";

// A Mantine Drawer renders through a portal, which a server render leaves out:
// show its children in place so the Sheets list can be read.
vi.mock("@mantine/core", async (orig) => {
  const real = await orig<typeof import("@mantine/core")>();
  return {
    ...real,
    Drawer: ({ opened, title, children }: { opened: boolean; title?: React.ReactNode; children?: React.ReactNode }) =>
      opened ? (
        <div>
          {title}
          {children}
        </div>
      ) : null,
  };
});

import { PuzzleDrawer } from "./PuzzleDrawer";

const sheet = (id: number, name: string, extra: Record<string, unknown> = {}) => ({
  id,
  name,
  page_id: `P${id}`,
  url: `https://example.test/${id}`,
  manual: false,
  ...extra,
});

function render(sheets: unknown[]): string {
  const puzzle = {
    id: 7,
    name: "Soup Test",
    sheets,
    mini_puzzles: [],
    tags: [],
    rounds: [],
    notes: [],
    answers: [],
    given_answers: [],
    status: "Unstarted",
  } as unknown as Puzzle;
  const detail = { hunt: { uid: "h1", archived: false, can_manage: true }, groups: [], puzzles: [] } as unknown as HuntDetail;
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <MemoryRouter>
          <PuzzleDrawer puzzle={puzzle} detail={detail} voice={{} as unknown as LiveVoice} onClose={() => {}} />
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>,
  ).replace(/<style[^>]*>.*?<\/style>/g, "");
}

// The sheets with an unlink button and those with a bin, in list order.
const offered = (html: string, what: "Unlink" | "Delete") =>
  [...html.matchAll(new RegExp(`aria-label="${what} sheet ([^"]*)"`, "g"))].map((m) => m[1]);
const both = (html: string) => [offered(html, "Unlink"), offered(html, "Delete")];

describe("PuzzleDrawer sheets list", () => {
  it("offers unlink and delete on an ordinary sheet", () => {
    expect(both(render([sheet(1, "Scratch")]))).toEqual([["Scratch"], ["Scratch"]]);
  });
  it("offers neither on the matching tab, only on the ordinary sheet beside it", () => {
    const html = render([sheet(1, "Scratch"), sheet(2, "Matching", { matching: true })]);
    expect(html).toContain("Matching");
    expect(both(html)).toEqual([["Scratch"], ["Scratch"]]);
  });
  it("offers the same two on a registered tab, but neither on one listed from the puzzle's own file", () => {
    const html = render([
      sheet(1, "scratch", { manual: true, registered: false }),
      sheet(2, "Grid copy", { manual: true, registered: true }),
    ]);
    expect(html).toContain("scratch");
    expect(both(html)).toEqual([["Grid copy"], ["Grid copy"]]);
    // The note stands in for the buttons, so only the one without them has it.
    expect(html.match(/manually added/g)).toHaveLength(1);
    expect(html.indexOf("manually added")).toBeLessThan(html.indexOf("Grid copy"));
  });
  it("still offers both when matching is absent (an older payload)", () => {
    expect(both(render([sheet(1, "A"), sheet(2, "B")]))).toEqual([["A", "B"], ["A", "B"]]);
  });
});
