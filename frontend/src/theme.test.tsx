import { describe, expect, it } from "vitest";
import type { ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ActionIcon, Button, MantineProvider } from "@mantine/core";
import { theme } from "./theme";

const html = (node: ReactElement) => renderToStaticMarkup(<MantineProvider theme={theme}>{node}</MantineProvider>);
const BLUE = "var(--mantine-color-blue-light)";

// Blue means "this does something": a light button with no colour of its own is blue,
// while the theme's own colour (ink) is grey.
describe("theme: light buttons", () => {
  it("draws a light button with no colour of its own in blue", () => {
    expect(html(<Button variant="light">Add</Button>)).toContain(`--button-bg:${BLUE}`);
    expect(html(<ActionIcon variant="light" aria-label="Add" />)).toContain(`--ai-bg:${BLUE}`);
  });
  it("leaves a light button that names its colour alone", () => {
    const grape = html(<Button variant="light" color="grape">New group</Button>);
    expect(grape).toContain("--button-bg:var(--mantine-color-grape-light)");
    expect(grape).not.toContain(BLUE);
    expect(html(<ActionIcon variant="light" color="green" aria-label="Save" />)).not.toContain(BLUE);
  });
  it("leaves other kinds of button in ink", () => {
    expect(html(<Button>New hunt</Button>)).not.toContain(BLUE);
    expect(html(<Button variant="subtle">Reset filters</Button>)).not.toContain(BLUE);
    expect(html(<ActionIcon variant="subtle" aria-label="Notes" />)).not.toContain(BLUE);
  });
});
