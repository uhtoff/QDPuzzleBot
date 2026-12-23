/** A strip thumbnail. A plain picture is the usual square crop; a jigsaw board
 *  (a picture with `piece` marks) shows whole, its pieces drawn on it at
 *  thumbnail scale, so the strip says what the board looks like now. Pieces
 *  only, no ink. Live, as the mark-up list is (useMarkup). */
import { useState } from "react";
import { Box, Image } from "@mantine/core";
import { useMarkup } from "../api";
import { piecesUnder } from "../lib/pieces";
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
  const natural = given ?? loaded;
  const pieces = piecesUnder(marks);
  if (pieces.length === 0 || !natural || natural.w <= 0 || natural.h <= 0) {
    return (
      <Image src={src} alt={alt} h={THUMB} w={THUMB} fit="cover" radius="sm"
             onLoad={(e) => setLoaded({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
    );
  }
  const k = THUMB / Math.max(natural.w, natural.h);
  const bw = natural.w * k, bh = natural.h * k;
  return (
    <Box data-board-thumb style={{
      position: "relative", width: THUMB, height: THUMB, overflow: "hidden", pointerEvents: "none",
      borderRadius: "var(--mantine-radius-sm)",
    }}>
      <div style={{
        position: "absolute", left: (THUMB - bw) / 2, top: (THUMB - bh) / 2, width: bw, height: bh,
        overflow: "hidden",
      }}>
        <img src={src} alt={alt} style={{ display: "block", width: "100%", height: "100%" }} />
        <MarkupPieces marks={pieces} boardW={bw} boardH={bh} selectedIds={NONE_SELECTED} />
      </div>
    </Box>
  );
}
