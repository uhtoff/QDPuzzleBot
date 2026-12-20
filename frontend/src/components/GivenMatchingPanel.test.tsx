import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AdditionalSheet, HuntDetail, Puzzle } from "../types";
import { givenCount, formatExpected, formatNeed } from "../lib/matching";
import type { GivenFilter } from "../lib/givenMatching";
import { given, givenFixture } from "../lib/givenMatchingFixture";
import { GivenMatchingPanel } from "./GivenMatchingPanel";

/** Visible text: tags and React's text-node separators removed, whitespace collapsed. */
function textOf(html: string): string {
  return html
    .replace(/<style[^>]*>.*?<\/style>/g, "")
    .replace(/<!-- -->/g, "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ");
}

const detail = (canManage: boolean) =>
  ({ hunt: { uid: "h1", archived: false, can_manage: canManage }, board: [] }) as unknown as HuntDetail;

function render(p: Puzzle, o: { canManage?: boolean; filter?: GivenFilter; layout?: "desktop" | "phone" } = {}): string {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <GivenMatchingPanel puzzle={p} detail={detail(o.canManage ?? false)} layout={o.layout ?? "desktop"}
          initialFilter={o.filter} />
      </MantineProvider>
    </QueryClientProvider>,
  ).replace(/<style[^>]*>.*?<\/style>/g, "");
}

/** The rows of the table whose body follows `marker`, each as its cells' text. */
function rowsOf(html: string, testId: string): string[][] {
  const table = html.match(new RegExp(`<table[^>]*data-testid="${testId}"[^>]*>(.*?)</table>`))?.[1] ?? "";
  const body = table.match(/<tbody[^>]*>(.*?)<\/tbody>/)?.[1] ?? "";
  return [...body.matchAll(/<tr[^>]*>(.*?)<\/tr>/g)].map((m) =>
    [...m[1].matchAll(/<td[^>]*>(.*?)<\/td>/g)].map((c) => textOf(c[1]).trim()));
}

describe("GivenMatchingPanel (static markup on the given fixture)", () => {
  const fx = givenFixture();

  it("the default filter (Unplaced) lists only the unplaced answer", () => {
    const rows = rowsOf(render(fx), "given-answers-table");
    expect(rows.map((r) => r[0])).toEqual(["DELTA"]);
  });

  it("with All, the five rows are in order with their length and the minis they are on", () => {
    const rows = rowsOf(render(fx, { filter: "all" }), "given-answers-table");
    expect(rows.map((r) => r.slice(0, 3))).toEqual([
      ["ARIEL", "5", "Split Pea"],
      ["BAKER", "5", "Split Pea, Oxtail"],
      ["CAROL", "5", "Feeds nothing"],
      ["DELTA", "5", ""],
      ["MOCK TURTLE SOUP", "14", "Mock Turtle"],
    ]);
  });

  it("each mini reads its Assigned, Expect and Need as formatExpected and formatNeed give them", () => {
    const rows = rowsOf(render(fx), "given-minis-table");
    const minis = fx.mini_puzzles.map((m, i) => {
      const c = givenCount(m, fx.given_answers!);
      return [String(i + 1), m.name, String(c.assigned), formatExpected(c), formatNeed(c)];
    });
    expect(minis).toEqual([
      ["1", "Split Pea", "2", "2", "0"],
      ["2", "Oxtail", "1", "1?", "0?"],
      ["3", "Mock Turtle", "1", "–", ""],
    ]);
    expect(rows.slice(0, 3)).toEqual(minis);
    expect(rows[3][1]).toBe("Feeds nothing");
  });

  it("every answer and mini row is a keyboard-reachable toggle", () => {
    const html = render(fx, { filter: "all" });
    const rows = html.match(/<tr[^>]*cursor:\s*pointer[^>]*>/g) ?? [];
    expect(rows.length).toBe(5 + 3 + 1); // five answers, three minis, Feeds nothing
    for (const r of rows) {
      expect(r).toContain('role="button"');
      expect(r).toContain('tabindex="0"');
    }
    // Answers and minis can be selected, so say whether they are; Feeds nothing is only a target.
    expect(rows.filter((r) => r.includes('aria-pressed="false"'))).toHaveLength(5 + 3);
  });

  it("the head shows the fixture's totals", () => {
    const text = textOf(render(fx));
    expect(text).toContain("Still needed 0");
    expect(text).toContain("Unplaced 1");
    expect(text).toContain("Tap an answer, then a mini. Or tap a mini to fill it.");
  });

  it("Rebuild tab is for an organiser only", () => {
    expect(render(fx)).not.toContain("Rebuild tab");
    expect(render(fx, { canManage: true })).toContain("Rebuild tab");
  });

  it("Open matching tab links to the puzzle's matching tab, and is absent without one", () => {
    expect(render(fx)).not.toContain("Open matching tab");
    const sheet: AdditionalSheet = { id: 3, name: "Matching", page_id: "9", url: "https://example.test/m", manual: false, matching: true };
    const other: AdditionalSheet = { id: 4, name: "Work", page_id: "8", url: "https://example.test/w", manual: true };
    const html = render({ ...fx, sheets: [other, sheet] });
    expect(html).toMatch(/<a[^>]*href="https:\/\/example\.test\/m"[^>]*target="_blank"[^>]*>(?:(?!<\/a>).)*Open matching tab/);
  });

  it("Back to unplaced is not offered with nothing selected", () => {
    expect(render(fx, { filter: "all" })).not.toContain("Back to unplaced");
  });

  it("each table has an empty state", () => {
    const text = textOf(render({ ...fx, given_answers: [], mini_puzzles: [] }));
    expect(text).toContain("No given answers match.");
    expect(text).toContain("No minis.");
  });

  it("a temporary (not yet saved) answer's row is dimmed and not a button", () => {
    const p = givenFixture({ given_answers: [...fx.given_answers!, given(-1, "PENDING", 6)] });
    const html = render(p);
    const row = html.match(/<tr[^>]*>(?:(?!<\/tr>).)*PENDING(?:(?!<\/tr>).)*<\/tr>/)?.[0] ?? "";
    expect(row).toContain("PENDING");
    const tag = row.match(/^<tr[^>]*>/)![0];
    expect(tag).toContain("opacity:0.5");
    expect(tag).not.toContain("role=");
    expect(tag).not.toContain("aria-pressed");
    expect(tag).not.toContain("tabindex");
    expect(row).not.toContain("Actions for PENDING");
  });

  it("a solved mini shows its answer as a badge by its name", () => {
    const p = givenFixture({ mini_puzzles: fx.mini_puzzles.map((m, i) => (i === 1 ? { ...m, solved: true, solution: "BROTH" } : m)) });
    const rows = rowsOf(render(p), "given-minis-table");
    expect(rows[1][1]).toBe("Oxtail BROTH");
    expect(rows[0][1]).toBe("Split Pea");
    expect(render(p)).toMatch(/mantine-Badge-root[^>]*>(?:(?!<\/span>).)*BROTH/);
  });

  it("phone layout shows the two tabs", () => {
    const text = textOf(render(fx, { layout: "phone" }));
    expect(text).toContain("Answers · 1");
    expect(text).toContain("Minis · need 0");
  });
});
