import { afterEach, describe, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HuntInfoPanel, HuntSheetsList } from "./HuntInfoPanel";

const SHEETS = [
  { id: 7, name: "Scratch pad", page_id: "1", url: "https://docs.google.com/spreadsheets/d/abc/edit#gid=1" },
  { id: 8, name: "Alt text", page_id: "2", url: "https://docs.google.com/spreadsheets/d/abc/edit#gid=2" },
];

function render(node: ReactElement) {
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>{node}</MantineProvider>
    </QueryClientProvider>,
  );
}

// The list the panel's "Hunt working sheets" button opens. It is rendered on its
// own here because the panel keeps it in a popover, which is closed in static markup.
function html(props: { editable: boolean; canManage: boolean }) {
  return render(<HuntSheetsList uid="HUNT01" hunt_sheets={SHEETS} onDelete={() => {}} {...props} />);
}

const START = Date.UTC(2026, 11, 3, 18, 0) / 1000;
const END = Date.UTC(2026, 11, 5, 18, 0) / 1000;

function panel(props: Partial<Parameters<typeof HuntInfoPanel>[0]> = {}) {
  return render(
    <HuntInfoPanel
      uid="HUNT01" url="https://hunt.example" start_timestamp={START} end_timestamp={END}
      sheet_url={null} solved_sheet_url={null} drive_folder_url={null}
      matching_sheet_url={null} sheet_mode="groups"
      hunt_sheets={SHEETS} editable canManage={false} username="" password="" {...props}
    />,
  );
}

// Removing a hunt working sheet deletes its Google tab and is organiser-tier on the
// server; adding one is open to everyone.
describe("HuntInfoPanel hunt working sheets", () => {
  it("offers an organiser unlink and the bin on each sheet", () => {
    const out = html({ editable: true, canManage: true });
    for (const name of ["Scratch pad", "Alt text"]) {
      expect(out).toContain(`aria-label="Unlink sheet ${name}"`);
      expect(out).toContain(`aria-label="Delete sheet ${name}"`);
    }
  });
  it("offers a solver neither, but still lists the sheets and the Add box", () => {
    const out = html({ editable: true, canManage: false });
    expect(out).not.toMatch(/(Unlink|Delete) sheet/);
    expect(out).toContain("Scratch pad");
    expect(out).toContain("Alt text");
    expect(out).toContain("New hunt sheet name (optional)");
  });
  it("offers nothing to change on an archived hunt", () => {
    const out = html({ editable: false, canManage: false });
    expect(out).not.toMatch(/(Unlink|Delete) sheet/);
    expect(out).not.toContain("New hunt sheet name (optional)");
    expect(out).toContain("Scratch pad");
  });
});

describe("HuntInfoPanel", () => {
  afterEach(() => vi.useRealTimers());

  it("opens the working sheets from a button that carries their count", () => {
    expect(panel()).toContain("Hunt working sheets (2)");
    // Nothing to list and nothing to add: no button.
    expect(panel({ hunt_sheets: [], editable: false })).not.toContain("Hunt working sheets");
    // Nothing yet, but one can be added.
    expect(panel({ hunt_sheets: [], editable: true })).toContain("Hunt working sheets (0)");
  });

  it("names the hunt's spreadsheet for what it holds in each sheet mode", () => {
    const sheet_url = "https://docs.google.com/spreadsheets/d/abc";
    for (const sheet_mode of ["groups", "files"] as const) {
      const out = panel({ sheet_url, sheet_mode });
      expect(out).toContain("Reference sheet");
      expect(out).not.toContain("Google Sheet");
    }
    const tabs = panel({ sheet_url, sheet_mode: "tabs" });
    expect(tabs).toContain("Google Sheet");
    expect(tabs).not.toContain("Reference sheet");
  });

  it("links the Meta Matching tab only once there is one", () => {
    expect(panel()).not.toContain("Meta Matching");
    const url = "https://docs.google.com/spreadsheets/d/abc/edit#gid=55";
    const out = panel({ matching_sheet_url: url });
    expect(out).toContain("Meta Matching");
    expect(out).toContain(`href="${url}"`);
  });

  it("offers the shared login to copy, and keeps the password out of the page until it is shown", () => {
    const out = panel({ username: "quarantine-team", password: "carousel-42" });
    expect(out).toContain("quarantine-team");
    expect(out).toContain('aria-label="Copy username"');
    expect(out).toContain('aria-label="Copy password"');
    expect(out).toContain('aria-label="Show password"');
    expect(out).not.toContain("carousel-42");
  });

  it("leaves the login out when the hunt has none", () => {
    const out = panel();
    expect(out).not.toContain("Login");
    expect(out).not.toContain("Copy username");
  });

  it("counts down to whichever comes next, the start or the end", () => {
    vi.useFakeTimers({ now: START * 1000 - 2 * 3600_000 });
    expect(panel()).toMatch(/Starts [^<]*<span[^>]*>\(in 2h\)/);
    vi.setSystemTime(START * 1000 + 5.5 * 3600_000);
    expect(panel()).toMatch(/Ends [^<]*<span[^>]*>\(in 1d 18h\)/);
    vi.setSystemTime(END * 1000 + 60_000);
    const ended = panel();
    expect(ended).toContain("Ended ");
    expect(ended).not.toContain("(in ");
    expect(panel({ end_timestamp: null })).toContain("No end date");
  });

  it("folds the login behind a button at phone width, and puts the solved count on the clock's line", () => {
    const login = { username: "quarantine-team", password: "carousel-42" };
    const phone = panel({ ...login, compact: true, solvedText: "10/21 solved" });
    expect(phone).toMatch(/<button[^>]*>.*?Login.*?<\/button>/s);
    // Closed until it is opened: neither the name nor its copy button is in the page.
    expect(phone).not.toContain("quarantine-team");
    expect(phone).not.toContain("Copy username");
    expect(phone).toContain("10/21 solved");
    // A laptop has the login in the line and the count in the page's own bar, not here.
    const laptop = panel({ ...login, solvedText: "10/21 solved" });
    expect(laptop).toContain("quarantine-team");
    expect(laptop).not.toContain("10/21 solved");
  });

  it("has no Login button at phone width for a hunt with no login", () => {
    expect(panel({ compact: true })).not.toContain("Login");
  });
});
