import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { addGivenOptions, editGivenOptions, removeGivenOptions } from "../api";
import { duplicates, editRepeats, planAdd, withoutDuplicates } from "../lib/given";
import type { GivenAnswer, Puzzle } from "../types";
import { GivenAnswersSection } from "./GivenAnswersSection";

const g = (id: number, answer: string): GivenAnswer => ({ id, answer, position: id, feeds_nothing: false });
const LIST = [g(1, "ADULTERATING"), g(2, "ARIEL"), g(3, "BAKER")];

const puzzle = (given?: GivenAnswer[]) =>
  ({ id: 7, name: "P", ...(given ? { given_answers: given } : {}) }) as unknown as Puzzle;

function render(p: Puzzle): string {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <GivenAnswersSection puzzle={p} huntUid="h1" editable />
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
    const done = run(qc, addGivenOptions(qc, "h1"),
      { puzzleId: 7, text: "carol\ndelta", duplicates: "ask", shown: ["CAROL", "DELTA"] });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "BAKER", "CAROL", "DELTA"]);
    expect(shown()[1]).toEqual(["ADULTERATING", "ARIEL", "BAKER", "CAROL", "DELTA"]); // every column
    net.ok({ added: 2, given_answers: [...LIST, g(4, "CAROL"), g(5, "DELTA")] });
    await done;
    expect(JSON.parse(String(net.calls[0].init.body))).toEqual({ text: "carol\ndelta", duplicates: "ask" });
  });

  it("asks about a paste that repeats the list; 'Add without duplicates' sends duplicates: skip", async () => {
    const existing = LIST.map((x) => x.answer);
    const plan = planAdd(existing, "ariel\ncarol");
    expect(plan).toMatchObject({ kind: "ask", duplicates: ["ARIEL"] });
    if (plan.kind !== "ask") return;
    const { qc, shown } = setup();
    const net = pendingFetch();
    const done = run(qc, addGivenOptions(qc, "h1"),
      { puzzleId: 7, text: "ariel\ncarol", duplicates: "skip", shown: withoutDuplicates(existing, plan.items) });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "BAKER", "CAROL"]);
    net.ok({ added: 1, given_answers: [...LIST, g(4, "CAROL")] });
    await done;
    expect(JSON.parse(String(net.calls[0].init.body)).duplicates).toBe("skip");
    expect(duplicates(existing, plan.items)).toEqual(["ARIEL"]);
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

  it("asks before an edit that matches another given answer, and sends confirm_duplicate on Change", async () => {
    expect(editRepeats(LIST, 3, "ariel")).toBe(true);
    const { qc, shown } = setup();
    const net = pendingFetch();
    const done = run(qc, editGivenOptions(qc, "h1"),
      { puzzleId: 7, answerId: 3, answer: "ariel", confirmDuplicate: true });
    await tick();
    expect(shown()[0]).toEqual(["ADULTERATING", "ARIEL", "ARIEL"]);
    net.ok({ given_answers: [LIST[0], LIST[1], g(3, "ARIEL")] });
    await done;
    expect(net.calls[0].init.method).toBe("PATCH");
    expect(JSON.parse(String(net.calls[0].init.body))).toEqual({ answer: "ariel", confirm_duplicate: true });
  });
});
