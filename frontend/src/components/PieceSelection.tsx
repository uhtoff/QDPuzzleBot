/** The selected piece's handles and its Lock / Remove buttons, drawn inside the
 *  editor's zoomed box in board px. Both are divided by the zoom so they stay
 *  the same size on screen; the handle hits are worked out by pieceHandleAt
 *  from the same geometry, so what is drawn is what a press grabs. */
import { Button, Group, Paper, Tooltip } from "@mantine/core";
import { IconLock, IconLockOpen, IconTrash } from "@tabler/icons-react";
import { HANDLE_PX, layerBounds } from "../lib/overlay/geometry";
import { pieceHandleSpots } from "../lib/pieceEdit";
import { pieceToLayer } from "../lib/pieces";
import type { MediaMark } from "../types";

type Props = {
  mark: MediaMark;
  boardW: number;
  boardH: number;
  /** Screen px per board px. */
  zoom: number;
  onToggleLock: () => void;
  onRemove: () => void;
};

const HANDLE_FILL = "var(--mantine-color-body)";
const HANDLE_LINE = "var(--mantine-color-blue-6)";

export function PieceSelection({ mark, boardW, boardH, zoom, onToggleLock, onRemove }: Props) {
  const locked = !!mark.shape.locked;
  const spots = pieceHandleSpots(mark, boardW, boardH, zoom);
  const b = layerBounds(pieceToLayer(mark, boardW, boardH));
  const side = (HANDLE_PX * 1.25) / zoom;
  const dot = (x: number, y: number, round: boolean, name: string) => (
    <div key={name} data-handle={name} style={{
      position: "absolute", left: x - side / 2, top: y - side / 2, width: side, height: side,
      boxSizing: "border-box", border: `${1.5 / zoom}px solid ${HANDLE_LINE}`, background: HANDLE_FILL,
      borderRadius: round ? "50%" : 0, pointerEvents: "none",
    }} />
  );
  const top = { x: (spots.nw.x + spots.ne.x) / 2, y: (spots.nw.y + spots.ne.y) / 2 };
  return (
    <>
      {!locked && (
        <>
          <svg style={{ position: "absolute", left: 0, top: 0, width: 1, height: 1, overflow: "visible", pointerEvents: "none" }}>
            <line x1={top.x} y1={top.y} x2={spots.rotate.x} y2={spots.rotate.y}
                  stroke={HANDLE_LINE} strokeWidth={1.5 / zoom} />
          </svg>
          {(["nw", "ne", "se", "sw"] as const).map((h) => dot(spots[h].x, spots[h].y, false, h))}
          {dot(spots.rotate.x, spots.rotate.y, true, "rotate")}
        </>
      )}
      {/* Below the piece, at a constant size on screen. Presses here are the buttons'
          own: the frame must not take them as a press on the board. */}
      <Paper shadow="sm" p={4} withBorder
             onPointerDown={(e) => e.stopPropagation()}
             onDoubleClick={(e) => e.stopPropagation()}
             style={{
               position: "absolute", left: b.x + b.w / 2, top: b.y + b.h + 10 / zoom,
               transform: `scale(${1 / zoom}) translateX(-50%)`, transformOrigin: "0 0",
               lineHeight: "normal", pointerEvents: "auto", zIndex: 3, whiteSpace: "nowrap",
             }}>
        <Group gap={4} wrap="nowrap">
          <Button size="xs" variant="light"
                  leftSection={locked ? <IconLockOpen size={14} /> : <IconLock size={14} />}
                  onClick={onToggleLock}>
            {locked ? "Unlock" : "Lock"}
          </Button>
          <Tooltip label="Unlock to remove" disabled={!locked}>
            {/* A disabled button gets no pointer events, so the tooltip hangs on a wrapper. */}
            <span style={{ display: "inline-block" }}>
              <Button size="xs" variant="light" color="red" leftSection={<IconTrash size={14} />}
                      disabled={locked} onClick={onRemove}>
                Remove
              </Button>
            </span>
          </Tooltip>
        </Group>
      </Paper>
    </>
  );
}
