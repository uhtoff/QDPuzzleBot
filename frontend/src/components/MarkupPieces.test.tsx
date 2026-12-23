import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MantineProvider } from "@mantine/core";
import { markupKey } from "../api";
import type { MediaMark } from "../types";
import { MarkupCanvas } from "./MarkupCanvas";
import { MarkupPieces, PieceBox } from "./MarkupPieces";

const piece = (id: number, media: number, cx: number, cy: number, w: number, ar: number, rot: number, locked = false) =>
  ({ id, media_id: 1, kind: "piece", text: null, style: {},
     shape: { points: [[cx, cy]], media, w, ar, rot, locked } }) as unknown as MediaMark;
const pen = (id: number) =>
  ({ id, media_id: 1, kind: "pen", text: null, style: { colour: "#e03131", width: 0.003, opacity: 1, arrow: false },
     shape: { points: [[0.1, 0.1], [0.2, 0.2]] } }) as unknown as MediaMark;

const BW = 800, BH = 400;
const render = (marks: MediaMark[], selected: number[] = []) =>
  renderToStaticMarkup(<MarkupPieces marks={marks} boardW={BW} boardH={BH} selectedIds={new Set(selected)} />);

describe("MarkupPieces", () => {
  it("draws each piece as its source image, in stored order, sized and placed from the mark", () => {
    const html = render([piece(5, 77, 0.5, 0.25, 0.25, 0.5, 30), piece(3, 66, 0.1, 0.2, 0.1, 2, 0)]);
    const a = html.indexOf('src="/api/media/77"');
    const b = html.indexOf('src="/api/media/66"');
    expect(a).toBeGreaterThan(-1);
    expect(b).toBeGreaterThan(a);
    // 0.25 of 800 wide = 200, height 200 * 0.5 = 100, centred on (400, 100).
    expect(html).toContain("width:200px;height:100px");
    expect(html).toContain("translate(300px, 50px) rotate(30deg)");
    // 0.1 of 800 = 80 wide, 160 tall, centred on (80, 80).
    expect(html).toContain("width:80px;height:160px");
    expect(html).toContain("translate(40px, 0px) rotate(0deg)");
  });
  it("only pieces: other marks are drawn elsewhere", () => {
    const html = render([pen(1), piece(2, 66, 0.5, 0.5, 0.2, 1, 0)]);
    expect(html.match(/<img/g)).toHaveLength(1);
  });
  it("a locked piece has the lock badge; an unlocked one has none", () => {
    const html = render([piece(1, 66, 0.3, 0.3, 0.2, 1, 0, true), piece(2, 77, 0.6, 0.6, 0.2, 1, 0)]);
    expect(html.match(/aria-label="Locked"/g)).toHaveLength(1);
    expect(html.indexOf('aria-label="Locked"')).toBeLessThan(html.indexOf('src="/api/media/77"'));
  });
  it("the selected piece is outlined", () => {
    expect(render([piece(1, 66, 0.3, 0.3, 0.2, 1, 0)], [1])).toContain("data-selected=\"true\"");
    expect(render([piece(1, 66, 0.3, 0.3, 0.2, 1, 0)], [])).not.toContain("data-selected");
  });
  it("every selected piece is outlined, and only those", () => {
    const html = render([piece(1, 66, 0.3, 0.3, 0.2, 1, 0), piece(2, 67, 0.5, 0.3, 0.2, 1, 0), piece(3, 68, 0.7, 0.3, 0.2, 1, 0)], [1, 3]);
    const selectedOf = (id: number) => new RegExp(`data-piece="${id}"[^>]*data-selected="true"`).test(html);
    expect([1, 2, 3].map(selectedOf)).toEqual([true, false, true]);
  });
  it("a source that will not load is a labelled box, not a broken image", () => {
    const html = renderToStaticMarkup(
      <PieceBox mark={piece(1, 66, 0.3, 0.3, 0.2, 1, 0)} boardW={BW} boardH={BH} selected={false} failed onFailed={() => {}} />);
    expect(html).toContain("Image removed");
    expect(html).not.toContain("<img");
  });
});

describe("MarkupCanvas layers", () => {
  it("pieces sit between the base image and the SVG ink layer", () => {
    const qc = new QueryClient();
    qc.setQueryData(markupKey(1), [pen(1), piece(2, 66, 0.5, 0.5, 0.2, 1, 0)]);
    const html = renderToStaticMarkup(
      <QueryClientProvider client={qc}><MantineProvider><MarkupCanvas mediaId={1} alt="Board" /></MantineProvider></QueryClientProvider>);
    const base = html.indexOf('src="/api/media/1"');
    const pieceAt = html.indexOf('src="/api/media/66"');
    const svg = html.indexOf("<svg viewBox=\"0 0 1 1\"");
    expect(base).toBeGreaterThan(-1);
    expect(pieceAt).toBeGreaterThan(base);
    expect(svg).toBeGreaterThan(pieceAt);
  });
});
