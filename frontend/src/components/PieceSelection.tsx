/** The selected piece's handles and its Lock / Remove buttons, drawn inside the
 *  editor's zoomed box in board px. Both are divided by the zoom so they stay
 *  the same size on screen; the handle hits are worked out by pieceHandleAt
 *  from the same geometry, so what is drawn is what a press grabs. */
import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import { ActionIcon, Button, Group, Paper, Tooltip } from "@mantine/core";
import {
  IconChevronDown, IconChevronsDown, IconChevronsUp, IconChevronUp, IconLock, IconLockOpen, IconTrash,
} from "@tabler/icons-react";
import { HANDLE_PX, layerBounds } from "../lib/overlay/geometry";
import { pieceHandleSpots, placePieceBar } from "../lib/pieceEdit";
import { pieceToLayer } from "../lib/pieces";
import type { StackPlan } from "../lib/pieceStack";
import type { MediaMark } from "../types";

type Props = {
  mark: MediaMark;
  boardW: number;
  boardH: number;
  /** Screen px per board px. */
  zoom: number;
  /** The board <img> and the clipping frame: the bar is kept inside the frame on screen. */
  imgRef: RefObject<HTMLImageElement | null>;
  frameRef: RefObject<HTMLDivElement | null>;
  onToggleLock: () => void;
  onRemove: () => void;
  /** What each stacking button would save, or null where it is not available. */
  stack: Record<"forward" | "backward" | "front" | "back", StackPlan | null>;
  onSetZ: (plan: StackPlan | null) => void;
};

const HANDLE_FILL = "var(--mantine-color-body)";
const HANDLE_LINE = "var(--mantine-color-blue-6)";

export function PieceSelection({ mark, boardW, boardH, zoom, imgRef, frameRef, onToggleLock, onRemove, stack, onSetZ }: Props) {
  const barRef = useRef<HTMLDivElement>(null);
  /** The bar's top-left in board px, once measured; until then just below the piece. */
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const locked = !!mark.shape.locked;
  const spots = pieceHandleSpots(mark, boardW, boardH, zoom);
  const b = layerBounds(pieceToLayer(mark, boardW, boardH));
  // Measured after every render, so a pan, zoom or drag moves it in the same frame the transform
  // lands. It settles: the state only changes when the position does.
  useLayoutEffect(() => {
    const img = imgRef.current?.getBoundingClientRect();
    const frame = frameRef.current?.getBoundingClientRect();
    const bar = barRef.current;
    if (!img || !frame || !bar || !img.width) return;
    const k = img.width / boardW; // screen px per board px
    const p = placePieceBar(
      { x: img.left - frame.left + b.x * k, y: img.top - frame.top + b.y * k, w: b.w * k, h: b.h * k },
      { w: frame.width, h: frame.height }, { w: bar.offsetWidth, h: bar.offsetHeight },
    );
    const x = (frame.left + p.left - img.left) / k, y = (frame.top + p.top - img.top) / k;
    setAt((o) => (o && Math.abs(o.x - x) < 0.01 && Math.abs(o.y - y) < 0.01 ? o : { x, y }));
  });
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
      {/* Below the piece (above it, or pinned inside the frame, when there is no room), at a
          constant size on screen. Presses here are the buttons' own: the frame must not take
          them as a press on the board. */}
      <Paper ref={barRef} shadow="sm" p={4} withBorder
             onPointerDown={(e) => e.stopPropagation()}
             onDoubleClick={(e) => e.stopPropagation()}
             style={{
               position: "absolute", left: at ? at.x : b.x + b.w / 2, top: at ? at.y : b.y + b.h + 10 / zoom,
               transform: `scale(${1 / zoom})${at ? "" : " translateX(-50%)"}`, transformOrigin: "0 0",
               lineHeight: "normal", pointerEvents: "auto", zIndex: 3, whiteSpace: "nowrap",
             }}>
        <Group gap={4} wrap="nowrap">
          <Button size="xs" variant="light"
                  leftSection={locked ? <IconLockOpen size={14} /> : <IconLock size={14} />}
                  onClick={onToggleLock}>
            {locked ? "Unlock" : "Lock"}
          </Button>
          {([
            ["Forward", "forward", <IconChevronUp size={16} key="f" />],
            ["Backward", "backward", <IconChevronDown size={16} key="b" />],
            ["To front", "front", <IconChevronsUp size={16} key="tf" />],
            ["To back", "back", <IconChevronsDown size={16} key="tb" />],
          ] as const).map(([label, key, icon]) => (
            <Tooltip key={key} label={locked ? "Unlock to move it" : label}>
              {/* A disabled button gets no pointer events, so the tooltip hangs on a wrapper. */}
              <span style={{ display: "inline-block" }}>
                <ActionIcon variant="light" size="md" aria-label={label} data-stack={key}
                            disabled={locked || stack[key] == null} onClick={() => onSetZ(stack[key])}>
                  {icon}
                </ActionIcon>
              </span>
            </Tooltip>
          ))}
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
