/** The selected piece's handles and its Lock / Remove buttons, drawn inside the
 *  editor's zoomed box in board px. Both are divided by the zoom so they stay
 *  the same size on screen; the handle hits are worked out by pieceHandleAt
 *  from the same geometry, so what is drawn is what a press grabs. */
import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import { ActionIcon, Button, Group, Paper, Text, Tooltip } from "@mantine/core";
import {
  IconChevronDown, IconChevronsDown, IconChevronsUp, IconChevronUp, IconLock, IconLockOpen, IconTrash,
} from "@tabler/icons-react";
import { layerBounds } from "../lib/overlay/geometry";
import { HANDLE_SIDE, pieceHandleSpots, placePieceBar } from "../lib/pieceEdit";
import { pieceToLayer } from "../lib/pieces";
import { groupBounds, groupLabel } from "../lib/pieceSelect";
import type { StackPlan } from "../lib/pieceStack";
import type { Point } from "../lib/overlay/types";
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

type Bounds = { x: number; y: number; w: number; h: number };

/** Where a bar under the box `b` (board px) goes: its ref, and its style inside the zoomed box.
 *  Below the box (above it, or pinned inside the frame, when there is no room), at a constant
 *  size on screen, and clear of the rotate handle (`rotate`, board px; null when none is drawn). */
function useBarPlacement(
  b: Bounds, boardW: number, zoom: number,
  imgRef: RefObject<HTMLImageElement | null>, frameRef: RefObject<HTMLDivElement | null>,
  rotate: Point | null = null,
) {
  const barRef = useRef<HTMLDivElement>(null);
  /** The bar's top-left in board px, once measured; until then just below the box. */
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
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
      rotate && { x: img.left - frame.left + rotate.x * k, y: img.top - frame.top + rotate.y * k },
    );
    const x = (frame.left + p.left - img.left) / k, y = (frame.top + p.top - img.top) / k;
    setAt((o) => (o && Math.abs(o.x - x) < 0.01 && Math.abs(o.y - y) < 0.01 ? o : { x, y }));
  });
  const style: React.CSSProperties = {
    position: "absolute", left: at ? at.x : b.x + b.w / 2, top: at ? at.y : b.y + b.h + 10 / zoom,
    transform: `scale(${1 / zoom})${at ? "" : " translateX(-50%)"}`, transformOrigin: "0 0",
    lineHeight: "normal", pointerEvents: "auto", zIndex: 3, whiteSpace: "nowrap",
  };
  return { barRef, style };
}

/** The bar for a selected group (pieces, and ink, text and stamps): what it holds, Lock / Unlock
 *  for its pieces, and Remove for all of it. There are no handles: a group is moved by dragging
 *  any of its members. */
export function PieceGroupBar({ marks, boardW, boardH, zoom, imgRef, frameRef, onToggleLock, onRemove }: {
  marks: MediaMark[]; boardW: number; boardH: number; zoom: number;
  imgRef: RefObject<HTMLImageElement | null>; frameRef: RefObject<HTMLDivElement | null>;
  onToggleLock: () => void; onRemove: () => void;
}) {
  const b = groupBounds(marks, boardW, boardH) ?? { x: 0, y: 0, w: 0, h: 0 };
  const { barRef, style } = useBarPlacement(b, boardW, zoom, imgRef, frameRef);
  const pieces = marks.filter((m) => m.kind === "piece");
  /** Whether nothing here can be removed: every member is a locked piece. */
  const allLocked = marks.every((m) => m.shape.locked);
  const piecesLocked = pieces.length > 0 && pieces.every((m) => m.shape.locked);
  const anyLocked = marks.some((m) => m.shape.locked);
  return (
    <Paper ref={barRef} shadow="sm" p={4} withBorder data-piece-group-bar
           onPointerDown={(e) => e.stopPropagation()}
           onDoubleClick={(e) => e.stopPropagation()}
           style={style}>
      <Group gap={6} wrap="nowrap">
        <Text size="xs" fw={500} px={4}>{groupLabel(marks)}</Text>
        {/* Only pieces lock, so a group of ink alone has no lock button. */}
        {pieces.length > 0 && (
          <Button size="xs" variant="light"
                  leftSection={piecesLocked ? <IconLockOpen size={14} /> : <IconLock size={14} />}
                  onClick={onToggleLock}>
            {piecesLocked ? "Unlock all" : "Lock all"}
          </Button>
        )}
        <Tooltip label={allLocked ? "Unlock to remove" : "The locked pieces stay"} disabled={!anyLocked}>
          {/* A disabled button gets no pointer events, so the tooltip hangs on a wrapper. */}
          <span style={{ display: "inline-block" }}>
            <Button size="xs" variant="light" color="red" leftSection={<IconTrash size={14} />}
                    disabled={allLocked} onClick={onRemove}>
              Remove
            </Button>
          </span>
        </Tooltip>
      </Group>
    </Paper>
  );
}

export function PieceSelection({ mark, boardW, boardH, zoom, imgRef, frameRef, onToggleLock, onRemove, stack, onSetZ }: Props) {
  const locked = !!mark.shape.locked;
  const spots = pieceHandleSpots(mark, boardW, boardH, zoom);
  const b = layerBounds(pieceToLayer(mark, boardW, boardH));
  const { barRef, style: barStyle } = useBarPlacement(b, boardW, zoom, imgRef, frameRef, locked ? null : spots.rotate);
  const side = HANDLE_SIDE / zoom;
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
             style={barStyle}>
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
