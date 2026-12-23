/** A strip thumbnail. A plain picture is the usual square crop; a jigsaw board
 *  (a picture with `piece` marks) shows whole, its pieces drawn on it at
 *  thumbnail scale, so the strip says what the board looks like now. Pieces
 *  only, no ink. Live, as the mark-up list is (useMarkup). */
import { useState } from "react";
import { Box, Image } from "@mantine/core";
import { useMarkup } from "../api";
import { piecesUnder } from "../lib/pieces";
import { boardGrow, NO_GROW } from "../lib/boardExtent";
import { samplePlainColour } from "../lib/boardColour";
import type { MediaMark } from "../types";
import { MarkupPieces } from "./MarkupPieces";

const NONE_SELECTED: ReadonlySet<number> = new Set();

export const THUMB = 64;

export function BoardThumb({ mediaId, src, alt = "" }: { mediaId: number; src: string; alt?: string }) {
  const { data: marks = [] } = useMarkup(mediaId);
  return <BoardThumbView src={src} marks={marks} alt={alt} />;
}

/** The thumbnail for given marks. `natural` is the picture's own size: until it
 *  is known (or while no piece is on it) the plain crop is shown. */
export function BoardThumbView({ src, marks, natural: given = null, alt = "" }: {
  src: string; marks: MediaMark[]; natural?: { w: number; h: number } | null; alt?: string;
}) {
  const [loaded, setLoaded] = useState<{ w: number; h: number } | null>(null);
  const [colour, setColour] = useState<string | null>(null);
  const natural = given ?? loaded;
  const pieces = piecesUnder(marks);
  if (pieces.length === 0 || !natural || natural.w <= 0 || natural.h <= 0) {
    return (
      <Image src={src} alt={alt} h={THUMB} w={THUMB} fit="cover" radius="sm"
             onLoad={(e) => setLoaded({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
    );
  }
  // The board as big as it has grown to hold its pieces (see boardExtent), fitted to the square.
  const g = boardGrow(pieces, natural.w, natural.h);
  const k = THUMB / Math.max(natural.w * (1 + g.l + g.r), natural.h * (1 + g.t + g.b));
  const bw = natural.w * k, bh = natural.h * k;
  const ew = bw * (1 + g.l + g.r), eh = bh * (1 + g.t + g.b);
  return (
    <Box data-board-thumb style={{
      position: "relative", width: THUMB, height: THUMB, overflow: "hidden", pointerEvents: "none",
      borderRadius: "var(--mantine-radius-sm)",
    }}>
      {/* The grown board, in a flat board's own colour; the picture sits inside it. */}
      <div style={{
        position: "absolute", left: (THUMB - ew) / 2, top: (THUMB - eh) / 2, width: ew, height: eh,
        overflow: "hidden", background: g !== NO_GROW && colour ? colour : undefined,
      }}>
        <div style={{ position: "absolute", left: g.l * bw, top: g.t * bh, width: bw, height: bh }}>
          <img src={src} alt={alt} style={{ display: "block", width: "100%", height: "100%" }}
               onLoad={(e) => setColour(samplePlainColour(e.currentTarget))} />
          <MarkupPieces marks={pieces} boardW={bw} boardH={bh} selectedIds={NONE_SELECTED} />
        </div>
      </div>
    </Box>
  );
}
