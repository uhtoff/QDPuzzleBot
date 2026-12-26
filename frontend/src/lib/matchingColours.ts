// The colours the two Matching panels (the hunt's, and a puzzle's given answers) share, so
// they read as one family. Every one follows the colour scheme: fixed light tints here put
// pale text on pale green, blue and yellow in dark mode (user, 2026-12-26). In light mode
// they are the tints the panels always had; in dark, Mantine's own translucent "light"
// variant of the same colour, which keeps the text readable.

const tint = (light: string, colour: string) =>
  `light-dark(var(--mantine-color-${light}), var(--mantine-color-${colour}-light))`;

/** A row's background: "sel" the one picked, "target" somewhere a tap will place it,
 *  "remove" somewhere a tap will take it off. */
export const rowBg = (kind: "sel" | "target" | "remove" | null): string | undefined =>
  kind === "sel" ? tint("blue-1", "blue")
    : kind === "target" ? tint("green-0", "green")
      : kind === "remove" ? tint("red-1", "red") : undefined;

/** The "Filling X" banner across the top while fill mode is on. */
export const FILL_BANNER_BG = tint("yellow-0", "yellow");
export const FILL_BANNER_BORDER = "light-dark(var(--mantine-color-yellow-3), var(--mantine-color-yellow-8))";

/** The line between the two lists and under the panel's header, and the fainter one between
 *  rows. The light values are the greys the panels always used. */
export const DIVIDER = "light-dark(var(--mantine-color-gray-3), var(--mantine-color-dark-4))";
export const ROW_LINE = "light-dark(var(--mantine-color-gray-2), var(--mantine-color-dark-5))";
