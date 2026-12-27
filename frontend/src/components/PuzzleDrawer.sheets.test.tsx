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

// How many remove controls the whole sheets list renders.
const removeCount = (html: string) => (html.match(/aria-label="Remove sheet"/g) ?? []).length;

describe("PuzzleDrawer sheets list", () => {
  it("offers remove on an ordinary sheet", () => {
    const html = render([sheet(1, "Scratch")]);
    expect(html).toContain("Scratch");
    expect(removeCount(html)).toBe(1);
  });
  it("offers no remove on the matching tab, only on the ordinary sheet beside it", () => {
    const html = render([sheet(1, "Scratch"), sheet(2, "Matching", { matching: true })]);
    expect(html).toContain("Matching");
    expect(html).toContain("Scratch");
    expect(removeCount(html)).toBe(1);
    // The one remove control belongs to Scratch, which comes first.
    expect(html.indexOf('aria-label="Remove sheet"')).toBeGreaterThan(html.indexOf("Scratch"));
    expect(html.indexOf('aria-label="Remove sheet"')).toBeLessThan(html.indexOf("Matching"));
  });
  it("offers to take a registered tab off the list, but not one listed from the puzzle's own file", () => {
    const html = render([
      sheet(1, "scratch", { manual: true, registered: false }),
      sheet(2, "Grid copy", { manual: true, registered: true }),
    ]);
    expect(removeCount(html)).toBe(0);
    expect(html.match(/aria-label="Take off the list"/g)).toHaveLength(1);
    expect(html.indexOf('aria-label="Take off the list"')).toBeGreaterThan(html.indexOf("Grid copy"));
  });
  it("still offers remove when matching is absent (an older payload)", () => {
    expect(removeCount(render([sheet(1, "A"), sheet(2, "B")]))).toBe(2);
  });
});
