import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { EvidenceItem, HuntDetail } from "../types";
import { useSetEvidenceUsed } from "../api";
import { EvidencePanel } from "./EvidencePanel";

const ev = (id: number, note: string, over: Partial<EvidenceItem> = {}): EvidenceItem =>
  ({
    id, note, source_puzzle_id: null, source_puzzle_name: null, source_sheet_id: null,
    source_sheet_name: null, source_region_id: null, source_region_name: null,
    target_puzzle_id: null, target_puzzle_name: null, media_id: null, media_url: null,
    created_at: null, used: null, ...over,
  }) as EvidenceItem;

const detail = {
  hunt: { uid: "h1", archived: false },
  hunt_sheets: [],
  board: [{ puzzles: [
    { id: 5, name: "Solved One", solved: true, mini_puzzles: [] },
    { id: 6, name: "Open One", solved: false, mini_puzzles: [] },
  ] }],
} as unknown as HuntDetail;

const ITEMS = [
  ev(1, "FOLLOWS-SOLVED", { target_puzzle_id: 5 }),
  ev(2, "OPEN-TARGET", { target_puzzle_id: 6 }),
  ev(3, "MARKED-USED", { used: true }),
  ev(4, "MARKED-NOT-USED", { target_puzzle_id: 5, used: false }),
];

function render(client: QueryClient) {
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <MantineProvider><EvidencePanel uid="h1" detail={detail} /></MantineProvider>
    </QueryClientProvider>,
  );
}
const seeded = () => {
  const c = new QueryClient();
  c.setQueryData(["evidence", "h1"], ITEMS);
  return c;
};

describe("EvidencePanel used rows", () => {
  it("hides used rows by default and offers the Show used switch", () => {
    const html = render(seeded());
    expect(html).toContain("Show used");
    expect(html).toContain("OPEN-TARGET");
    expect(html).toContain("MARKED-NOT-USED");  // explicit not-used beats the solved target
    expect(html).not.toContain("FOLLOWS-SOLVED");
    expect(html).not.toContain("MARKED-USED");
    expect(html).toContain("4 items".replace("4", "2"));
  });
  it("labels the toggle by current state; only marked rows offer Follow puzzle solved", () => {
    const html = render(seeded());
    expect(html.match(/aria-label="Mark used"/g)?.length).toBe(2);
    expect(html).not.toContain("Mark not used"); // those rows are hidden
    expect(html.match(/aria-label="Follow puzzle solved"/g)?.length).toBe(1);
  });
  it("says every clue is used when all of them are hidden for being used", () => {
    const c = new QueryClient();
    c.setQueryData(["evidence", "h1"], [ITEMS[0], ITEMS[2]]);
    const html = render(c);
    expect(html).toContain("Every clue is used. Switch on Show used to see them.");
    expect(html).not.toContain("No clues logged yet");
  });
  it("says no clues are logged only when there are none", () => {
    const c = new QueryClient();
    c.setQueryData(["evidence", "h1"], []);
    const html = render(c);
    expect(html).toContain("No clues logged yet");
    expect(html).not.toContain("Every clue is used");
  });
});

describe("useSetEvidenceUsed", () => {
  // api.ts reads the CSRF token from document.cookie; the node environment has no document.
  beforeEach(() => vi.stubGlobal("document", { cookie: "" }));
  afterEach(() => vi.unstubAllGlobals());

  function mutatorFor(client: QueryClient) {
    let mutate!: ReturnType<typeof useSetEvidenceUsed>["mutate"];
    function Probe() { mutate = useSetEvidenceUsed("h1").mutate; return null; }
    renderToStaticMarkup(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    return mutate;
  }
  const used = (c: QueryClient) =>
    (c.getQueryData(["evidence", "h1"]) as EvidenceItem[]).map((i) => i.used);

  it("writes the mark into the cache before the server answers, and PATCHes {used}", async () => {
    const fetchMock = vi.fn(() => new Promise<Response>(() => {})); // never answers
    vi.stubGlobal("fetch", fetchMock);
    const c = seeded();
    mutatorFor(c)({ itemId: 2, used: true });
    await vi.waitFor(() => expect(used(c)).toEqual([null, true, true, false]));
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/evidence/2");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body as string)).toEqual({ used: true });
  });

  it("rolls the cache back when the server refuses", async () => {
    let refuse!: () => void;
    const fetchMock = vi.fn(() => new Promise<Response>((resolve) => {
      refuse = () => resolve(new Response(JSON.stringify({ error: "bad_used" }), { status: 400 }));
    }));
    vi.stubGlobal("fetch", fetchMock);
    const c = seeded();
    mutatorFor(c)({ itemId: 2, used: true });
    await vi.waitFor(() => expect(used(c)).toEqual([null, true, true, false])); // optimistic first
    refuse();
    await vi.waitFor(() => expect(used(c)).toEqual([null, null, true, false])); // then undone
  });
});
