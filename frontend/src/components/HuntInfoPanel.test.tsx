import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HuntInfoPanel } from "./HuntInfoPanel";

const SHEETS = [
  { id: 7, name: "Scratch pad", page_id: "1", url: "https://docs.google.com/spreadsheets/d/abc/edit#gid=1" },
  { id: 8, name: "Alt text", page_id: "2", url: "https://docs.google.com/spreadsheets/d/abc/edit#gid=2" },
];

function html(props: { editable: boolean; canManage: boolean }) {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <HuntInfoPanel
          uid="HUNT01" url="https://hunt.example" start_timestamp={null} end_timestamp={null}
          sheet_url={null} solved_sheet_url={null} drive_folder_url={null}
          hunt_sheets={SHEETS} username="" password="" {...props}
        />
      </MantineProvider>
    </QueryClientProvider>,
  );
}

// Removing a hunt working sheet deletes its Google tab and is organiser-tier on the
// server; adding one is open to everyone.
describe("HuntInfoPanel hunt working sheets", () => {
  it("offers an organiser the bin on each sheet", () => {
    const out = html({ editable: true, canManage: true });
    expect(out).toContain('aria-label="Remove hunt sheet Scratch pad"');
    expect(out).toContain('aria-label="Remove hunt sheet Alt text"');
  });
  it("offers a solver no bin, but still lists the sheets and the Add box", () => {
    const out = html({ editable: true, canManage: false });
    expect(out).not.toContain("Remove hunt sheet");
    expect(out).toContain("Scratch pad");
    expect(out).toContain("Alt text");
    expect(out).toContain("New hunt sheet name (optional)");
  });
  it("offers nothing to change on an archived hunt", () => {
    const out = html({ editable: false, canManage: false });
    expect(out).not.toContain("Remove hunt sheet");
    expect(out).not.toContain("New hunt sheet name (optional)");
    expect(out).toContain("Scratch pad");
  });
});
