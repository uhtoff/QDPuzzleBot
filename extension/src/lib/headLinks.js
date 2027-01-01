// The panel header's links for the chat it shows: its sheet, its Discord channel and its
// page on the hunt site, in the dashboard's order (PuzzleLinks), then the hunt's Reference sheet, each only
// when there is one. All appear on every page, the one you are on included, so the header never moves.
// Icons are Tabler's (MIT, https://tabler.io/icons), as on the dashboard.

const ICONS = {
  sheet: ["M14 3v4a1 1 0 0 0 1 1h4", "M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2", "M8 11h8v7h-8l0 -7", "M8 15h8", "M11 11v7"],
  discord: [
    "M8 12a1 1 0 1 0 2 0a1 1 0 0 0 -2 0",
    "M14 12a1 1 0 1 0 2 0a1 1 0 0 0 -2 0",
    "M15.5 17c0 1 1.5 3 2 3c1.5 0 2.833 -1.667 3.5 -3c.667 -1.667 .5 -5.833 -1.5 -11.5c-1.457 -1.015 -3 -1.34 -4.5 -1.5l-.972 1.923a11.913 11.913 0 0 0 -4.053 0l-.975 -1.923c-1.5 .16 -3.043 .485 -4.5 1.5c-2 5.667 -2.167 9.833 -1.5 11.5c.667 1.333 2 3 3.5 3c.5 0 2 -2 2 -3",
    "M7 16.5c3.5 1 6.5 1 10 0",
  ],
  page: ["M4 7h3a1 1 0 0 0 1 -1v-1a2 2 0 0 1 4 0v1a1 1 0 0 0 1 1h3a1 1 0 0 1 1 1v3a1 1 0 0 0 1 1h1a2 2 0 0 1 0 4h-1a1 1 0 0 0 -1 1v3a1 1 0 0 1 -1 1h-3a1 1 0 0 1 -1 -1v-1a2 2 0 0 0 -4 0v1a1 1 0 0 1 -1 1h-3a1 1 0 0 1 -1 -1v-3a1 1 0 0 1 1 -1h1a2 2 0 0 0 0 -4h-1a1 1 0 0 1 -1 -1v-3a1 1 0 0 1 1 -1"],
  hunt_sheet: ["M19 4v16h-12a2 2 0 0 1 -2 -2v-12a2 2 0 0 1 2 -2h12", "M19 16h-12a2 2 0 0 0 -2 2", "M9 8h6"],
};

const web = (u) => typeof u === "string" && /^https?:\/\//i.test(u);

/** `[{kind, url, label, paths}]` for the links *puzzle* has, sheet → Discord → page → Reference. */
export function headLinks(puzzle) {
  if (!puzzle) return [];
  return [
    { kind: "sheet", url: puzzle.sheet_url, label: "Spreadsheet" },
    { kind: "discord", url: puzzle.discord_url, label: "Open in Discord" },
    { kind: "page", url: puzzle.page_url, label: puzzle.group_chat ? "Group page" : "Puzzle page" },
    { kind: "hunt_sheet", url: puzzle.hunt_sheet_url, label: "Reference sheet" },
  ]
    .filter((l) => web(l.url))
    .map((l) => ({ ...l, paths: ICONS[l.kind] }));
}
