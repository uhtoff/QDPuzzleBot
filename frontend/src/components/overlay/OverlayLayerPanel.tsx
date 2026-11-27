/** The selected layer's controls: opacity, blend, exact position / size /
 *  rotation, and the layer buttons (flip, crop, reset, background, match
 *  size, delete). Each field edit and each slider drag is one undo step. */
import {
  ActionIcon, Button, Group, NumberInput, SegmentedControl, SimpleGrid, Slider, Stack, Text, Tooltip,
} from "@mantine/core";
import { IconLink, IconLinkOff } from "@tabler/icons-react";
import { useState } from "react";
import { fullCrop, isFullCrop } from "../../lib/overlay/crop";
import { normalizeDeg, resetTransform, scaleFromPercent } from "../../lib/overlay/geometry";
import { applyCropActions, type OverlayAction, type OverlayState } from "../../lib/overlay/state";
import type { Blend, Layer } from "../../lib/overlay/types";

type Props = {
  state: OverlayState;
  dispatch: React.Dispatch<OverlayAction>;
};

const BLENDS: { value: Blend; label: string }[] = [
  { value: "normal", label: "Normal" },
  { value: "multiply", label: "Multiply (hide white)" },
  { value: "screen", label: "Screen (hide black)" },
  { value: "difference", label: "Difference" },
];

const round1 = (v: number) => Math.round(v * 10) / 10;

/** A number field that edits inside one gesture: opened on focus (or on the
 *  first change), closed on blur or Enter. While focused it shows what is
 *  typed, so partial input ("12.", "-") is not overwritten by the state. */
function Field({
  label, value, onValue, dispatch, step = 1, suffix,
}: {
  label: string; value: number; onValue: (v: number) => void;
  dispatch: React.Dispatch<OverlayAction>; step?: number; suffix?: string;
}) {
  const [typed, setTyped] = useState<number | string | null>(null);
  return (
    <NumberInput
      size="xs"
      label={label}
      hideControls
      step={step}
      decimalScale={1}
      suffix={suffix}
      value={typed ?? round1(value)}
      onFocus={() => dispatch({ type: "beginGesture" })}
      onBlur={() => {
        setTyped(null);
        dispatch({ type: "endGesture" });
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") dispatch({ type: "endGesture" });
      }}
      onChange={(v) => {
        setTyped(v);
        if (typeof v === "number" && Number.isFinite(v)) {
          dispatch({ type: "beginGesture" });
          onValue(v);
        }
      }}
    />
  );
}

function LayerControls({ state, dispatch, layer: l }: Props & { layer: Layer }) {
  const [locked, setLocked] = useState(true);
  const update = (patch: Partial<Layer>) => dispatch({ type: "updateLayer", id: l.id, patch });
  // The lock keeps the width:height ratio the field edit started from.
  const start = (state.gestureStart ?? state.scene).layers.find((x) => x.id === l.id) ?? l;
  const ratio = start.sy / start.sx;
  const setPercent = (axis: "x" | "y", v: number) => update(scaleFromPercent(axis, v, locked, l, ratio));
  const { cropMode, cropDraft } = state;
  const shownCrop = cropMode && cropDraft ? cropDraft : l.crop;

  return (
    <Stack gap="sm">
      <Text size="sm" fw={600} truncate>{l.label}</Text>

      <div>
        <Text size="xs" fw={500}>Opacity</Text>
        <Group gap="xs" wrap="nowrap">
          <Slider
            style={{ flex: 1 }}
            size="sm"
            min={0}
            max={100}
            label={null}
            aria-label="Opacity"
            value={Math.round(l.opacity * 100)}
            onChange={(v) => {
              dispatch({ type: "beginGesture" });
              update({ opacity: v / 100 });
            }}
            onChangeEnd={() => dispatch({ type: "endGesture" })}
          />
          <Text size="xs" w={36} ta="right">{Math.round(l.opacity * 100)}%</Text>
        </Group>
      </div>

      <div>
        <Text size="xs" fw={500}>Blend</Text>
        <SegmentedControl
          size="xs"
          fullWidth
          orientation="vertical"
          data={BLENDS}
          value={l.blend}
          onChange={(v) => update({ blend: v as Blend })}
        />
      </div>

      <SimpleGrid cols={2} spacing="xs" verticalSpacing="xs">
        <Field label="X" value={l.cx} dispatch={dispatch} onValue={(v) => update({ cx: v })} />
        <Field label="Y" value={l.cy} dispatch={dispatch} onValue={(v) => update({ cy: v })} />
        <Field label="Width" suffix="%" value={l.sx * 100} dispatch={dispatch} onValue={(v) => setPercent("x", v)} />
        <Field label="Height" suffix="%" value={l.sy * 100} dispatch={dispatch} onValue={(v) => setPercent("y", v)} />
        <Field label="Rotation" suffix="°" value={normalizeDeg(l.rot)} dispatch={dispatch}
               onValue={(v) => update({ rot: v })} />
        <Group align="flex-end" h="100%">
          <Tooltip label={locked ? "Width and height locked together" : "Width and height separate"}>
            <ActionIcon
              variant={locked ? "light" : "subtle"}
              aria-label="Lock width and height"
              aria-pressed={locked}
              onClick={() => setLocked((x) => !x)}
            >
              {locked ? <IconLink size={16} /> : <IconLinkOff size={16} />}
            </ActionIcon>
          </Tooltip>
        </Group>
      </SimpleGrid>

      {cropMode && (
        <Text size="xs" c="dimmed">Drag the crop box's edges or corners. Enter applies, Esc cancels.</Text>
      )}
      <SimpleGrid cols={2} spacing="xs" verticalSpacing="xs">
        <Button size="xs" variant="light" onClick={() => update({ flipX: !l.flipX })}>
          Flip horizontal
        </Button>
        {cropMode ? (
          <Button size="xs" onClick={() => applyCropActions(state).forEach(dispatch)}>Apply crop</Button>
        ) : (
          <Button size="xs" variant="light" onClick={() => dispatch({ type: "setCropMode", on: true })}>
            Crop
          </Button>
        )}
        <Button
          size="xs"
          variant="light"
          disabled={isFullCrop(l, shownCrop)}
          onClick={() =>
            cropMode
              ? dispatch({ type: "setCropDraft", crop: fullCrop(l) })
              : dispatch({ type: "setCrop", id: l.id, crop: fullCrop(l) })
          }
        >
          Reset crop
        </Button>
        {cropMode ? (
          <Button size="xs" variant="default" onClick={() => dispatch({ type: "setCropMode", on: false })}>
            Cancel crop
          </Button>
        ) : (
          <Button size="xs" variant="light" onClick={() => update(resetTransform(l, state.scene.background))}>
            Reset transform
          </Button>
        )}
        <Button size="xs" variant="light" onClick={() => dispatch({ type: "copySize" })}>
          Copy size
        </Button>
        <Button size="xs" variant="light" disabled={!state.copiedSize} onClick={() => dispatch({ type: "pasteSize" })}>
          Paste size
        </Button>
        <Button size="xs" variant="light" onClick={() => dispatch({ type: "promote", id: l.id })}>
          Use as background
        </Button>
        <Button size="xs" variant="light" color="red" onClick={() => dispatch({ type: "remove", id: l.id })}>
          Delete
        </Button>
      </SimpleGrid>
    </Stack>
  );
}

export function OverlayLayerPanel({ state, dispatch }: Props) {
  const layer = state.scene.layers.find((l) => l.id === state.selectedId);
  if (!layer) {
    return <Text size="sm" c="dimmed">Select a layer to edit it.</Text>;
  }
  // Keyed by layer: the lock and any half-typed field belong to one layer.
  return <LayerControls key={layer.id} state={state} dispatch={dispatch} layer={layer} />;
}
