import type { ComponentProps } from "react";
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { HuntDetail } from "../types";
import { ans, fixtureBoard, fixturePuzzles } from "../lib/matchingFixture";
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

  it("rows not yet on a meta have no ⋯ menu: a tap does what Also feeds would", () => {
    // The default Unassigned view lists LIME and the unsolved P6, neither on a meta.
    expect(html).not.toContain("Actions for LIME");
    expect(html).not.toContain("Actions for P6");
  });

  it("header shows the hunt totals", () => {
    expect(text).toContain("Still needed 8"); // Fire 1, Water 5, Sun 2 (listed since ruling 1e)
    expect(text).toContain("Unassigned 4");
    // It starts on Non-target puzzles, so an unplaced meta answer is neither counted nor listed.
    expect(text).not.toContain("M1 target");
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

  // The layout approved from a mock-up (ruling 1f, 2026-12-11).
  it("the Metas chip is replaced by a Show control over the answers list", () => {
    expect(text).toContain("Unassigned All Feeds nothing Show Non-target puzzles Target puzzles All puzzles");
  });
  it("a target puzzle's row carries a target tag naming its group, once Show lets it in", () => {
    const puzzles = fixturePuzzles().map((p) => (p.id === 100 ? { ...p, answers: [...p.answers, ans(13, "ASH")] } : p));
    const render = (show?: ComponentProps<typeof MatchingPanel>["show"]) => renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <MantineProvider>
          <MatchingPanel detail={{ hunt: { uid: "h1" }, board: fixtureBoard(puzzles) } as unknown as HuntDetail} uid="h1" layout="desktop" show={show} />
        </MantineProvider>
      </QueryClientProvider>,
    );
    // Left out of the list and the number to begin with.
    expect(textOf(render())).not.toContain("ASH");
    expect(textOf(render())).toContain("Unassigned 4");
    const withAsh = render(["all", () => {}]);
    expect(textOf(withAsh)).toContain("Unassigned 5");
    expect(textOf(withAsh)).toContain("M1 target ASH");
    expect(withAsh).toContain('title="Target of Fire"');
    // An ordinary puzzle's row has none.
    expect(textOf(withAsh)).toContain("P4 LIME");
  });
  it("each meta row has a side bar in its kind's board colour, and a metameta says so", () => {
    const cell = (name: string) => html.match(new RegExp(`<td[^>]*border-left:[^>]*>(?:(?!</td>).)*${name}(?:(?!</td>).)*</td>`))?.[0] ?? "";
    expect(cell("Fire")).toContain("border-left:5px solid var(--mantine-color-grape-6)");
    expect(cell("Sun")).toContain("border-left:5px solid var(--mantine-color-violet-6)");
    expect(textOf(cell("Sun"))).toContain("Sun metameta");
    expect(textOf(cell("Fire"))).not.toContain("meta");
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
