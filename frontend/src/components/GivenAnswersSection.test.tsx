import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { addGivenOptions, editGivenOptions, removeGivenOptions } from "../api";
import { planAddChoice, planEdit } from "../lib/given";
import type { GivenAnswer, Puzzle } from "../types";
import { GivenAnswersSection } from "./GivenAnswersSection";

const g = (id: number, answer: string): GivenAnswer => ({ id, answer, position: id, feeds_nothing: false });
const LIST = [g(1, "ADULTERATING"), g(2, "ARIEL"), g(3, "BAKER")];

const puzzle = (given?: GivenAnswer[]) =>
  ({ id: 7, name: "P", ...(given ? { given_answers: given } : {}) }) as unknown as Puzzle;

function render(p: Puzzle, onSortOntoMinis?: () => void): string {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <GivenAnswersSection puzzle={p} huntUid="h1" editable onSortOntoMinis={onSortOntoMinis} />
      </MantineProvider>
    </QueryClientProvider>,
  ).replace(/<style[^>]*>.*?<\/style>/g, "");
}

describe("GivenAnswersSection markup", () => {
  it("is not shown for a mini (no given_answers key)", () => {
    const html = render(puzzle());
    expect(html).not.toContain("Given answers");
    expect(html).not.toContain("Add given answers");
  });
  it("offers one quiet control, and no empty box, when there are none", () => {
    const html = render(puzzle([]));
    expect(html).toContain("Add given answers");
    expect(html).not.toContain("Given answers (");
  });
  it("shows a count and every given answer", () => {
    const html = render(puzzle(LIST));
    expect(html).toContain("Given answers (3)");
    for (const a of LIST) expect(html).toContain(a.answer);
    expect(html).not.toContain("Add given answers");
  });
});

describe("the Sort onto minis button", () => {
  const withMinis = (given: GivenAnswer[], minis: number) =>
    ({ ...puzzle(given), mini_puzzles: Array.from({ length: minis }, (_, i) => ({ id: 100 + i, name: `M${i}` })) }) as unknown as Puzzle;
  const open = () => {};
  it("is offered with given answers and at least one mini", () => {
    const html = render(withMinis(LIST, 2), open);
    expect(html).toContain("Sort onto minis");
    expect(html).not.toContain("Add minis to sort these onto.");
  });
  it("is replaced by a hint when there are given answers but no minis", () => {
    const html = render(withMinis(LIST, 0), open);
    expect(html).not.toContain("Sort onto minis");
    expect(html).toContain("Add minis to sort these onto.");
  });
  it("is absent, with no hint, when there are no given answers", () => {
    const html = render(withMinis([], 2), open);
    expect(html).not.toContain("Sort onto minis");
    expect(html).not.toContain("Add minis to sort these onto.");
  });
});

// The optimistic part, driven through the mutation cache: no DOM is needed.
function setup() {
  const qc = new QueryClient();
  qc.setQueryData(["hunt", "h1"], { board: [
    { tag_group_id: 1, puzzles: [{ id: 7, given_answers: LIST }] },
    { tag_group_id: 2, puzzles: [{ id: 7, given_answers: LIST }, { id: 8, given_answers: [] }] },
  ] });
  const shown = () => (qc.getQueryData(["hunt", "h1"]) as { board: { puzzles: Puzzle[] }[] })
    .board.map((b) => b.puzzles.find((p) => p.id === 7)?.given_answers?.map((x) => x.answer));
  return { qc, shown };
}

function pendingFetch() {
  let settle!: (r: Response) => void;
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => {
    calls.push({ url, init });
    return new Promise<Response>((r) => { settle = r; });
  }));
  const ok = (body: unknown) => settle(new Response(JSON.stringify(body), { status: 200 }));
  const fail = (status: number, body: unknown) => settle(new Response(JSON.stringify(body), { status }));
  return { calls, ok, fail };
}

const run = <V,>(qc: QueryClient, options: object, vars: V) =>
  qc.getMutationCache().build(qc, options as never).execute(vars as never);
const tick = () => new Promise((r) => setTimeout(r, 0));

describe("optimistic given-answer actions", () => {
  beforeEach(() => vi.stubGlobal("document", { cookie: "" }));
  afterEach(() => vi.unstubAllGlobals());

  it("adds a clean paste at once: chips appear before the request resolves", async () => {
    const { qc, shown } = setup();
    const net = pendingFetch();
    const d = planAddChoice(LIST.map((x) => x.answer), "carol\ndelta", "first");
    if (!("send" in d)) throw new Error("expected a send");
    const done = run(qc, addGivenOptions(qc, "h1"), { puzzleId: 7, ...d.send });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "BAKER", "CAROL", "DELTA"]);
    expect(shown()[1]).toEqual(["ADULTERATING", "ARIEL", "BAKER", "CAROL", "DELTA"]); // every column
    net.ok({ added: 2, given_answers: [...LIST, g(4, "CAROL"), g(5, "DELTA")] });
    await done;
    expect(JSON.parse(String(net.calls[0].init.body))).toEqual({ text: "carol\ndelta", duplicates: "ask" });
  });

  it("gives temporary chips from two adds in flight different ids", async () => {
    const { qc } = setup();
    // Both are settled at the end: a given write counts as in flight until it
    // settles (api.ts, givenInFlight), and that count outlives a test.
    const settles: ((r: Response) => void)[] = [];
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((r) => { settles.push(r); })));
    const first = run(qc, addGivenOptions(qc, "h1"), { puzzleId: 7, text: "x", duplicates: "ask", shown: ["X1", "X2"] }).catch(() => {});
    await tick();
    const second = run(qc, addGivenOptions(qc, "h1"), { puzzleId: 7, text: "y", duplicates: "ask", shown: ["Y1"] }).catch(() => {});
    await tick();
    const rows = (qc.getQueryData(["hunt", "h1"]) as { board: { puzzles: Puzzle[] }[] }).board[0].puzzles[0].given_answers!;
    const ids = rows.map((r) => r.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids).toHaveLength(LIST.length + 3);
    for (const settle of settles) settle(new Response("{}", { status: 500 }));
    await Promise.all([first, second]);
  });

  it("'Add without duplicates' sends duplicates: skip with only the new answers shown", async () => {
    const existing = LIST.map((x) => x.answer);
    const d = planAddChoice(existing, "ariel\ncarol\ndelta", "skip");
    if (!("send" in d)) throw new Error("expected a send");
    const { qc, shown } = setup();
    const net = pendingFetch();
    const done = run(qc, addGivenOptions(qc, "h1"), { puzzleId: 7, ...d.send });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "BAKER", "CAROL", "DELTA"]);
    net.ok({ added: 2, given_answers: [...LIST, g(4, "CAROL"), g(5, "DELTA")] });
    await done;
    expect(JSON.parse(String(net.calls[0].init.body)).duplicates).toBe("skip");
  });

  it("puts the chips back when the request fails", async () => {
    const { qc, shown } = setup();
    const net = pendingFetch();
    const done = run(qc, addGivenOptions(qc, "h1"),
      { puzzleId: 7, text: "carol", duplicates: "ask", shown: ["CAROL"] });
    await tick();
    expect(shown()[0]).toHaveLength(4);
    net.fail(400, { error: "answer_too_long", max: 250 });
    await expect(done).rejects.toThrow(/too long/);
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "BAKER"]);
  });

  it("removes a chip at once and restores it on failure", async () => {
    const { qc, shown } = setup();
    const net = pendingFetch();
    const done = run(qc, removeGivenOptions(qc, "h1"), { puzzleId: 7, answerId: 2 });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "BAKER"]);
    expect(net.calls[0].url).toBe("/api/puzzles/7/given/2");
    expect(net.calls[0].init.method).toBe("DELETE");
    net.fail(404, { error: "given_not_found" });
    await expect(done).rejects.toThrow();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "BAKER"]);
  });

  it("an edit confirmed with Change sends confirm_duplicate: true", async () => {
    expect(planEdit(LIST, 3, "ariel", false)).toEqual({ ask: true });
    const d = planEdit(LIST, 3, "ariel", true);
    if (!("send" in d)) throw new Error("expected a send");
    const { qc, shown } = setup();
    const net = pendingFetch();
    const done = run(qc, editGivenOptions(qc, "h1"),
      { puzzleId: 7, answerId: 3, answer: d.send.answer, confirmDuplicate: d.send.confirm_duplicate });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "ARIEL"]);
    net.ok({ given_answers: [LIST[0], LIST[1], g(3, "ARIEL")] });
    await done;
    expect(net.calls[0].init.method).toBe("PATCH");
    expect(JSON.parse(String(net.calls[0].init.body))).toEqual({ answer: "ariel", confirm_duplicate: true });
  });
});
