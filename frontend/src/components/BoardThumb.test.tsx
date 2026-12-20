import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import type { MediaMark } from "../types";
import { BoardThumbView } from "./BoardThumb";

const piece = (id: number, media: number) =>
  ({ id, media_id: 1, kind: "piece", text: null, style: {},
     shape: { points: [[0.5, 0.5]], media, w: 0.25, ar: 1, rot: 0, locked: false } }) as unknown as MediaMark;
const pen = { id: 9, media_id: 1, kind: "pen", text: null, style: {}, shape: { points: [[0, 0], [1, 1]] } } as unknown as MediaMark;

const render = (marks: MediaMark[], natural: { w: number; h: number } | null = { w: 400, h: 200 }) =>
  renderToStaticMarkup(<MantineProvider><BoardThumbView src="/api/media/1" marks={marks} natural={natural} /></MantineProvider>);

describe("BoardThumbView", () => {
  it("a board shows whole with each piece on it, in stored order, at thumbnail scale", () => {
    const html = render([piece(5, 77), piece(3, 66), pen]);
    expect(html).toContain("data-board-thumb");
    expect(html.indexOf('src="/api/media/77"')).toBeGreaterThan(-1);
    expect(html.indexOf('src="/api/media/66"')).toBeGreaterThan(html.indexOf('src="/api/media/77"'));
    // 400x200 in a 64 square: 64 x 32; a piece is 0.25 of the width = 16px.
    expect(html).toContain("width:64px;height:32px");
    expect(html).toContain("width:16px;height:16px");
    // Pieces only: the board and the two pieces are the only images.
    expect(html.match(/<img/g)).toHaveLength(3);
  });
  it("a plain picture, or one with only ink, has no piece layer and keeps the square crop", () => {
    for (const marks of [[], [pen]]) {
      const html = render(marks);
      expect(html).not.toContain("data-board-thumb");
      expect(html).not.toContain("data-piece");
      expect(html.match(/<img/g)).toHaveLength(1);
      expect(html).toContain("object-fit:cover");
    }
  });
});
