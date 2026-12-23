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
  it("a board grown by a piece past its edge is shown whole, the picture smaller inside it", () => {
    // 400x200. A 100x100 piece centred at y = 1.5 (300 px): its bottom is at 350, 0.75 past, so
    // the board grows 1.0 downwards: 400 x 400. In a 64 square that is 64 x 64, the picture 64 x 32
    // at its top, and the piece 16 px.
    const low = { ...piece(5, 77), shape: { points: [[0.5, 1.5]], media: 77, w: 0.25, ar: 1, rot: 0, locked: false } } as unknown as MediaMark;
    const html = render([low]);
    expect(html).toContain("left:0;top:0;width:64px;height:64px");
    expect(html).toContain("left:0;top:0;width:64px;height:32px");
    expect(html).toContain("width:16px;height:16px");
    // Grown to the left instead (a piece centred at x = -0.25): 0.625 wide of extra board, so the
    // picture is narrower and pushed right inside it.
    const left = { ...piece(6, 78), shape: { points: [[-0.25, 0.5]], media: 78, w: 0.25, ar: 1, rot: 0, locked: false } } as unknown as MediaMark;
    const wide = render([left]);
    // Extent 400 * 1.625 = 650 wide, 200 tall: k = 64 / 650; picture 39.38 x 19.69, offset 24.62.
    expect(wide).toMatch(/left:24\.6\d*px;top:0;width:39\.3\d*px;height:19\.6\d*px/);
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
