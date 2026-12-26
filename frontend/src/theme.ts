// The dashboard's one theme. Two decisions, both about reading a board for hours:
//
// - Type is Atkinson Hyperlegible Next, with its Mono for answers. It is drawn to
//   keep I, l and 1 apart, and O and 0: the difference an answer can turn on.
// - The chrome has no colour of its own. Buttons, links and ticks are ink, so the
//   colours left on the board all mean something about a puzzle: its status, its
//   kind, who is on it.
// - Blue is the exception, and it has one meaning: this still needs doing, or this
//   does something. A light button with no colour of its own is blue, like the
//   light blue of an unsolved puzzle (PuzzleTable.css).
import { ActionIcon, Anchor, Button, createTheme, virtualColor, type MantineColorsTuple } from "@mantine/core";

const SANS = "'Atkinson Hyperlegible Next Variable', system-ui, -apple-system, 'Segoe UI', sans-serif";
const MONO = "'Atkinson Hyperlegible Mono Variable', ui-monospace, Menlo, Consolas, monospace";

// Ink is a different grey on each scheme, so it is two ramps behind one virtual
// colour. Mantine reads fixed places in a ramp, and those are what is tuned here.
//   light scheme: 6 fills, writes links and light buttons, and tints; 7 when pointed at.
//   dark scheme:  8 fills (9 when pointed at), 6 tints, 3 writes light buttons, 4 writes links.
// Two things that look like shortcuts and are not: primaryShade moves every colour's
// shade (it washed the status colours out in dark), and autoContrast cannot read a
// virtual colour, so the dark fill is kept dark enough for white text.
const inkOnLight: MantineColorsTuple = [
  "#f3f4f6", "#e4e6ea", "#c8ccd3", "#a8aeb8", "#6e7683",
  "#40464f", "#2b3038", "#1b1f25", "#14171c", "#0d0f12",
];
const inkOnDark: MantineColorsTuple = [
  "#e6e9ed", "#dde0e5", "#d5d9df", "#c8ccd3", "#c8ccd3",
  "#a8aeb8", "#8b93a0", "#626975", "#565d69", "#6e7683",
];

const BLUE = {
  bg: "var(--mantine-color-blue-light)",
  hover: "var(--mantine-color-blue-light-hover)",
  color: "var(--mantine-color-blue-light-color)",
};

export const theme = createTheme({
  fontFamily: SANS,
  fontFamilyMonospace: MONO,
  headings: { fontFamily: SANS, fontWeight: "700" },
  colors: {
    inkOnLight,
    inkOnDark,
    ink: virtualColor({ name: "ink", light: "inkOnLight", dark: "inkOnDark" }),
  },
  primaryColor: "ink",
  components: {
    // An ink link is told from text by its underline, not its colour.
    Anchor: Anchor.extend({ defaultProps: { underline: "always" } }),
    Button: Button.extend({
      vars: (_theme, props) => props.variant === "light" && !props.color
        ? { root: { "--button-bg": BLUE.bg, "--button-hover": BLUE.hover, "--button-color": BLUE.color } }
        : { root: {} },
    }),
    ActionIcon: ActionIcon.extend({
      vars: (_theme, props) => props.variant === "light" && !props.color
        ? { root: { "--ai-bg": BLUE.bg, "--ai-hover": BLUE.hover, "--ai-color": BLUE.color } }
        : { root: {} },
    }),
  },
});
