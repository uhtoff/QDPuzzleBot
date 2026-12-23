/** Jigsaw pieces in the mark-up editor: each `piece` mark drawn as its source
 *  image, placed by its centre, width, aspect ratio and rotation. Rendered
 *  between the base image and the ink layer, so every other mark draws on top.
 *
 *  The pieces take no pointer events: the editor's frame hit-tests presses
 *  itself (topMarkAt, pieceHandleAt), the same way it does for ink, so a stroke
 *  drawn over a piece is still the thing a press on it grabs. */
import { useCallback, useEffect, useState } from "react";
import { IconLock } from "@tabler/icons-react";
import { alphaState, requestAlphaSample } from "../lib/pieceAlpha";
import { piecesUnder } from "../lib/pieces";
import type { MediaMark } from "../types";

type Props = {
  /** Every mark on the image; only the pieces are drawn, in stored order. */
  marks: MediaMark[];
  /** The board's size in the editor's own (unzoomed) px. */
  boardW: number;
  boardH: number;
  /** The selected pieces: each is outlined. */
  selectedIds: ReadonlySet<number>;
};

export function MarkupPieces({ marks, boardW, boardH, selectedIds }: Props) {
  /** Sources that failed to load, by media id: shown as a labelled box. */
  const [failed, setFailed] = useState<ReadonlySet<number>>(() => new Set());
  const onFailed = useCallback((media: number) => {
    setFailed((s) => (s.has(media) ? s : new Set(s).add(media)));
  }, []);
  return (
    <>
      {piecesUnder(marks).map((m) => (
        <PieceBox key={m.id} mark={m} boardW={boardW} boardH={boardH} selected={selectedIds.has(m.id)}
                  failed={failed.has(m.shape.media ?? 0)} onFailed={onFailed} />
      ))}
    </>
  );
}

/** One piece. Exported so its "Image removed" state can be rendered directly. */
export function PieceBox({ mark, boardW, boardH, selected, failed, onFailed }: {
  mark: MediaMark; boardW: number; boardH: number; selected: boolean; failed: boolean;
  onFailed: (media: number) => void;
}) {
  const [[x, y]] = mark.shape.points;
  const w = (mark.shape.w ?? 0) * boardW;
  const h = w * (mark.shape.ar ?? 1);
  const media = mark.shape.media ?? 0;
  // Sample the picture's alpha so a press on a see-through part reaches what is beneath.
  // data-alpha-ready lets a test wait for it.
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!media) return;
    let live = true;
    void requestAlphaSample(media).then(() => { if (live) setReady(typeof alphaState(media) === "object"); });
    return () => { live = false; };
  }, [media]);
  return (
    <div data-piece={mark.id} data-alpha-ready={ready ? "true" : undefined} data-selected={selected ? "true" : undefined}
         style={{
           position: "absolute", left: 0, top: 0, width: `${w}px`, height: `${h}px`,
           transform: `translate(${x * boardW - w / 2}px, ${y * boardH - h / 2}px) rotate(${mark.shape.rot ?? 0}deg)`,
           transformOrigin: "50% 50%", pointerEvents: "none", userSelect: "none",
           outline: selected ? "2px solid var(--mantine-color-blue-5)" : undefined,
         }}>
      {failed ? (
        <div style={{
          width: "100%", height: "100%", boxSizing: "border-box", display: "flex",
          alignItems: "center", justifyContent: "center", lineHeight: 1.2, fontSize: 12, textAlign: "center",
          border: "1px dashed var(--mantine-color-dimmed)", color: "var(--mantine-color-dimmed)",
          background: "var(--mantine-color-body)",
        }}>
          Image removed
        </div>
      ) : (
        <img src={`/api/media/${media}`} alt="" draggable={false} onError={() => onFailed(media)}
             style={{ display: "block", width: "100%", height: "100%" }} />
      )}
      {mark.shape.locked && (
        <span role="img" aria-label="Locked"
              style={{
                position: "absolute", top: 4, right: 4, width: 18, height: 18, borderRadius: "50%",
                display: "flex", alignItems: "center", justifyContent: "center",
                background: "var(--mantine-color-body)", color: "var(--mantine-color-text)",
                boxShadow: "0 0 0 1px var(--mantine-color-default-border)",
              }}>
          <IconLock size={12} />
        </span>
      )}
    </div>
  );
}
