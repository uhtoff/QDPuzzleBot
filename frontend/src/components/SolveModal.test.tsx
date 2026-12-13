import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SolveModal, type SolveTarget } from "./PuzzleEditCells";

// Mantine's Modal renders through a portal, which static markup never reaches:
// show its content inline so the form can be read.
vi.mock("@mantine/core", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@mantine/core")>();
  return {
    ...actual,
    Modal: ({ opened, children }: { opened: boolean; children: React.ReactNode }) =>
      opened ? <div>{children}</div> : null,
  };
});

const target = (solved: boolean): SolveTarget =>
  ({
    id: 7,
    name: "A Mini",
    solved,
    solution: solved ? "ALPHA" : null,
    answers: solved ? [{ id: 1, answer: "ALPHA", position: 1 }] : [],
    expected_answers: 1,
    expected_answers_confirmed: true,
  }) as unknown as SolveTarget;

const html = (puzzle: SolveTarget) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <SolveModal puzzle={puzzle} uid="h" onClose={() => {}} onReopen={() => false} />
      </MantineProvider>
    </QueryClientProvider>,
  );

// A mini takes several answers (stage 2b): its modal is an ordinary puzzle's.
describe("SolveModal on a mini puzzle (the modal no longer knows it is one)", () => {
  it("shows the Expected answers editor and Add answer, solved or not", () => {
    for (const solved of [false, true]) {
      const out = html(target(solved));
      expect(out).toContain("Expected answers");
      expect(out).toContain("Add answer");
    }
  });
});
