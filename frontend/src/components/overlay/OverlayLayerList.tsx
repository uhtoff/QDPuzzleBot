/** The overlay's layer list: top of the list = top of the stack, drag to
 *  reorder, eye to hide (Shift+click or Alt+click: solo), click to select. The background
 *  sits last, marked, not draggable, with its own visibility and opacity. */
import { DndContext, PointerSensor, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { ActionIcon, Badge, Box, Group, Slider, Stack, Text, Tooltip } from "@mantine/core";
import { IconEye, IconEyeOff } from "@tabler/icons-react";
import { useEffect, useRef } from "react";
import type { OverlayAction, OverlayState } from "../../lib/overlay/state";
import type { Crop } from "../../lib/overlay/types";
import type { OverlayImages } from "./OverlayEditor";

type Props = {
  state: OverlayState;
  dispatch: React.Dispatch<OverlayAction>;
  images: OverlayImages;
};

const THUMB = 40;

/** A small picture of the layer as it is cropped and flipped, drawn from the
 *  already-loaded source (no network). */
function Thumb({ source, crop, flipX }: { source: CanvasImageSource | undefined; crop: Crop; flipX: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    const ctx = c?.getContext("2d");
    if (!c || !ctx) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = THUMB * dpr;
    c.height = THUMB * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, THUMB, THUMB);
    if (!source || crop.w <= 0 || crop.h <= 0) return;
    const k = Math.min(THUMB / crop.w, THUMB / crop.h);
    const w = crop.w * k;
    const h = crop.h * k;
    ctx.translate(THUMB / 2, THUMB / 2);
    if (flipX) ctx.scale(-1, 1);
    ctx.drawImage(source, crop.x, crop.y, crop.w, crop.h, -w / 2, -h / 2, w, h);
  }, [source, crop.x, crop.y, crop.w, crop.h, flipX]);
  return (
    <canvas
      ref={ref}
      style={{
        width: THUMB, height: THUMB, flexShrink: 0, borderRadius: 4,
        background: "repeating-conic-gradient(#ddd 0% 25%, #fff 0% 50%) 50% / 10px 10px",
      }}
    />
  );
}

function EyeButton({
  visible, onToggle, onSolo,
}: { visible: boolean; onToggle: () => void; onSolo: () => void }) {
  return (
    <Tooltip label="Shift+click: show only this" openDelay={500}>
      <ActionIcon
        variant="subtle"
        color={visible ? "gray" : "red"}
        aria-label={visible ? "Hide" : "Show"}
        // Keep the click off the row: no select, and no drag start.
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          // Shift, as Windows window tools can take Alt+click; Alt still works.
          if (e.shiftKey || e.altKey) onSolo();
          else onToggle();
        }}
      >
        {visible ? <IconEye size={18} /> : <IconEyeOff size={18} />}
      </ActionIcon>
    </Tooltip>
  );
}

function rowStyle(selected: boolean): React.CSSProperties {
  return {
    padding: 4,
    borderRadius: 6,
    border: `1px solid ${selected ? "var(--mantine-color-blue-5)" : "var(--mantine-color-default-border)"}`,
    background: selected ? "var(--mantine-color-blue-light)" : undefined,
  };
}

function LayerRow({
  id, label, visible, selected, crop, flipX, source, dispatch,
}: {
  id: string; label: string; visible: boolean; selected: boolean; crop: Crop; flipX: boolean;
  source: CanvasImageSource | undefined; dispatch: React.Dispatch<OverlayAction>;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <Box
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      // Not a focus stop: there is no keyboard sensor, and a focused row would
      // count as a control and keep the editor's layer keys (arrows, H, …)
      // from working after a click. Focus falls to the dialog ("page" scope).
      tabIndex={-1}
      role={undefined}
      onClick={() => dispatch({ type: "select", id })}
      style={{
        ...rowStyle(selected),
        transform: CSS.Transform.toString(transform),
        transition,
        opacity: isDragging ? 0.5 : 1,
        cursor: isDragging ? "grabbing" : "grab",
        touchAction: "none",
      }}
    >
      <Group gap="xs" wrap="nowrap">
        <Thumb source={source} crop={crop} flipX={flipX} />
        <Text size="sm" truncate data-overlay-layer-name style={{ flex: 1, minWidth: 0, opacity: visible ? 1 : 0.5 }}>
          {label}
        </Text>
        <EyeButton
          visible={visible}
          onToggle={() => dispatch({ type: "toggleVisible", id })}
          onSolo={() => dispatch({ type: "solo", id })}
        />
      </Group>
    </Box>
  );
}

export function OverlayLayerList({ state, dispatch, images }: Props) {
  const { background, layers } = state.scene;
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));
  const top = [...layers].reverse(); // list order: top of the stack first

  function onDragEnd(e: DragEndEvent) {
    const { active, over } = e;
    if (!over || active.id === over.id) return;
    // Moving within the reversed list is the same move on the stack, so the
    // two ids' stack indices are the reorder's from/to (bottom → top).
    const from = layers.findIndex((l) => l.id === active.id);
    const to = layers.findIndex((l) => l.id === over.id);
    if (from === -1 || to === -1) return;
    dispatch({ type: "reorder", from, to });
  }

  return (
    <Stack gap={4}>
      <DndContext sensors={sensors} onDragEnd={onDragEnd}>
        <SortableContext items={top.map((l) => l.id)} strategy={verticalListSortingStrategy}>
          {top.map((l) => (
            <LayerRow
              key={l.id}
              id={l.id}
              label={l.label}
              visible={l.visible}
              selected={l.id === state.selectedId}
              crop={l.crop}
              flipX={l.flipX}
              source={images.get(l.id)}
              dispatch={dispatch}
            />
          ))}
        </SortableContext>
      </DndContext>
      {background && (
        <Box style={rowStyle(false)}>
          <Group gap="xs" wrap="nowrap">
            <Thumb source={images.get(background.id)} crop={background.crop} flipX={background.flipX} />
            <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
              <Group gap={4} wrap="nowrap">
                <Badge size="xs" variant="light">Background</Badge>
                <Text size="sm" truncate data-overlay-layer-name style={{ minWidth: 0, opacity: background.visible ? 1 : 0.5 }}>
                  {background.label}
                </Text>
              </Group>
              <Slider
                size="xs"
                min={0}
                max={100}
                label={(v) => `${v}%`}
                aria-label="Background opacity"
                value={Math.round(background.opacity * 100)}
                onChange={(v) => {
                  dispatch({ type: "beginGesture" });
                  dispatch({ type: "updateBackground", patch: { opacity: v / 100 } });
                }}
                onChangeEnd={() => dispatch({ type: "endGesture" })}
              />
            </Stack>
            <EyeButton
              visible={background.visible}
              onToggle={() => dispatch({ type: "toggleVisible", id: background.id })}
              onSolo={() => dispatch({ type: "solo", id: background.id })}
            />
          </Group>
        </Box>
      )}
    </Stack>
  );
}
