import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import { PresenceBadge } from "./PresenceBadge";

const wrap = (el: React.ReactElement) =>
  renderToStaticMarkup(<MantineProvider>{el}</MantineProvider>).replace(/<style[^>]*>.*?<\/style>/g, "");

describe("PresenceBadge", () => {
  it("singular for one person, with the count", () => {
    const html = wrap(<PresenceBadge count={1} />);
    expect(html).toContain("1 person on this puzzle (Puzzle Chat users)");
    expect(html).toContain(">1<");
  });
  it("plural for several", () => {
    expect(wrap(<PresenceBadge count={3} />)).toContain("3 people on this puzzle");
  });
  it("renders nothing at 0", () => {
    expect(wrap(<PresenceBadge count={0} />)).toBe("");
  });
});
