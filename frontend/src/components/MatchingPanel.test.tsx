import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { HuntDetail } from "../types";
import { fixtureBoard } from "../lib/matchingFixture";
import { MatchingPanel } from "./MatchingPanel";

/** Visible text: tags and React's text-node separators removed, whitespace collapsed. */
function textOf(html: string): string {
  return html
    .replace(/<style[^>]*>.*?<\/style>/g, "")
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
}

describe("MatchingPanel (static markup on the spec fixture)", () => {
  const detail = { hunt: { uid: "h1" }, board: fixtureBoard() } as unknown as HuntDetail;
  const html = renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <MatchingPanel detail={detail} uid="h1" layout="desktop" />
      </MantineProvider>
    </QueryClientProvider>,
  );
  const text = textOf(html);

  it("every clickable row is keyboard reachable", () => {
    const rows = html.match(/<tr[^>]*cursor:\s*pointer[^>]*>/g) ?? [];
    expect(rows.length).toBeGreaterThan(3);
    for (const r of rows) {
      expect(r).toContain('tabindex="0"');
      expect(r).toContain('role="button"');
    }
  });

  it("header shows the hunt totals", () => {
    expect(text).toContain("Still needed 8"); // Fire 1, Water 5, Sun 2 (listed since ruling 1e)
    expect(text).toContain("Unassigned 4");
  });
  it("metas list shows assigned+pending, expected guess, and over", () => {
    expect(text).toContain("3 +1");
    expect(text).toContain("6?");
    expect(text).toContain("1 over");
  });
  it("answers list defaults to the Unassigned filter: LIME and the unsolved P6 section", () => {
    expect(text).toContain("LIME");
    expect(text).toContain("Unsolved puzzles (1)");
    expect(text).not.toContain("KIWI");
  });

  it("phone layout shows the two tabs", () => {
    const t = textOf(
      renderToStaticMarkup(
        <QueryClientProvider client={new QueryClient()}>
          <MantineProvider>
            <MatchingPanel detail={detail} uid="h1" layout="phone" />
          </MantineProvider>
        </QueryClientProvider>,
      ),
    );
    expect(t).toMatch(/Answers · \d+/);
    expect(t).toContain("Metas · need 8");
  });
});
