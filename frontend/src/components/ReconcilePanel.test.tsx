import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ReconcilePanel, reconcilePartNote } from "./ReconcilePanel";

function html() {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <ReconcilePanel uid="HUNT01" />
      </MantineProvider>
    </QueryClientProvider>,
  );
}

/** The radio input for one choice of the Discord / Sheets / Both selector. */
function input(out: string, value: string): string {
  const found = out.match(new RegExp(`<input[^>]*value="${value}"[^>]*>`));
  if (!found) throw new Error(`no input for ${value}`);
  return found[0];
}

describe("ReconcilePanel half selector", () => {
  it("offers Both, Discord only and Sheets only", () => {
    const out = html();
    expect(out).toContain("Both");
    expect(out).toContain("Discord only");
    expect(out).toContain("Sheets only");
  });

  it("starts on Both, so a run is what it always was", () => {
    const out = html();
    expect(input(out, "all")).toContain("checked");
    expect(input(out, "discord")).not.toContain("checked");
    expect(input(out, "sheets")).not.toContain("checked");
  });
});

describe("reconcilePartNote", () => {
  it("says which half a one-sided run left unchecked, and nothing for both", () => {
    expect(reconcilePartNote("all")).toBeNull();
    expect(reconcilePartNote(undefined)).toBeNull();
    expect(reconcilePartNote("discord")).toBe("Discord only — Google Sheets were not checked.");
    expect(reconcilePartNote("sheets")).toBe("Sheets only — Discord channels were not checked.");
  });
});
