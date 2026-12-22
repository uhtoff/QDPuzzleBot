/** The overlay's first step when the puzzle has images (its own, or on its
 *  evidence): pick one as the background and tick any as layers. An image with mark-up offers
 *  "Include mark-up" (ticked by default), whichever role it gets.
 *
 *  OverlayAddPicker is the same choice once the overlay is open (Add images): the puzzle's
 *  pictures to tick as layers, and pictures from the computer. */
import { Button, Card, Checkbox, Group, Image, Radio, ScrollArea, Stack, Text } from "@mantine/core";
import { useCallback, useEffect, useState } from "react";
import { useMarkup } from "../../api";
import type { PickerImage } from "../../lib/overlay/pickerImages";
import { allLayerIds, selectAllState } from "../../lib/overlay/selectAll";
import { ComputerPicturesBox, useComputerPictures } from "../ComputerPictures";
import type { MediaMark } from "../../types";

export type OverlayStart = { id: string; label: string; url: string; marks?: MediaMark[] }[];

type Props = {
  images: PickerImage[];
  onStart: (chosen: OverlayStart) => void;
  onSkip: () => void;
};

const NO_MARKS: MediaMark[] = [];

/** What one image's mark-up query has told us so far. */
type MarkupInfo = { settled: boolean; marks: MediaMark[] };

/** One picker card. Its own component so each image can call useMarkup. */
function PickerCard({
  image, isBackground, isLayer, include, onBackground, onLayer, onInclude, onMarkup,
}: {
  image: PickerImage;
  isBackground: boolean;
  isLayer: boolean;
  include: boolean;
  /** Left out where there is no background to choose (Add images). */
  onBackground?: () => void;
  onLayer: (on: boolean) => void;
  onInclude: (on: boolean) => void;
  onMarkup: (key: string, info: MarkupInfo) => void;
}) {
  const label = image.label;
  const { data, isPending, isError } = useMarkup(image.mediaId);
  const settled = !isPending;
  const marks = data ?? NO_MARKS;
  useEffect(() => {
    onMarkup(image.key, { settled, marks });
  }, [image.key, settled, marks, onMarkup]);

  return (
    <Card withBorder padding="xs" w={200}>
      <Stack gap={6}>
        <Image src={image.url} alt={label} h={140} flex="none" fit="contain" radius="sm" />
        <Text size="sm" fw={500}>{label}</Text>
        {onBackground && <Radio label="Background" checked={isBackground} onChange={onBackground} />}
        <Checkbox label="Layer" checked={isLayer} disabled={isBackground}
                  onChange={(e) => onLayer(e.currentTarget.checked)} />
        {marks.length > 0 && (
          <Checkbox label="Include mark-up" checked={include}
                    onChange={(e) => onInclude(e.currentTarget.checked)} />
        )}
        {!settled && <Text size="xs" c="dimmed">Checking for mark-up…</Text>}
        {isError && <Text size="xs" c="red">Couldn't load its mark-up</Text>}
      </Stack>
    </Card>
  );
}

export function OverlayPicker({ images, onStart, onSkip }: Props) {
  const [bgId, setBgId] = useState<string | null>(images[0]?.key ?? null);
  const [layerIds, setLayerIds] = useState<Set<string>>(() => new Set());
  /** Images whose "Include mark-up" was unticked; ticked is the default. */
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const [markup, setMarkup] = useState<Map<string, MarkupInfo>>(() => new Map());

  const onMarkup = useCallback((id: string, info: MarkupInfo) => {
    setMarkup((m) => new Map(m).set(id, info));
  }, []);

  const toggle = (set: Set<string>, id: string, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(id);
    else next.delete(id);
    return next;
  };

  // Background first, then layers in strip order.
  const picked = [
    ...images.filter((im) => im.key === bgId),
    ...images.filter((im) => im.key !== bgId && layerIds.has(im.key)),
  ];
  const waiting = picked.some((im) => !markup.get(im.key)?.settled);

  const keys = images.map((im) => im.key);
  const selectAll = selectAllState(keys, bgId, layerIds);
  const layerCount = allLayerIds(keys, bgId).size;

  const start = () => {
    onStart(picked.map((im) => {
      const marks = markup.get(im.key)?.marks ?? [];
      return {
        id: im.key,
        label: im.label,
        url: im.url,
        ...(marks.length > 0 && !excluded.has(im.key) ? { marks } : {}),
      };
    }));
  };

  return (
    <Stack style={{ flex: 1, minHeight: 0 }}>
      <Text size="sm">Choose the background, and tick any images to lay over it.</Text>
      <Checkbox
        label="Select all"
        checked={selectAll === "all"}
        indeterminate={selectAll === "some"}
        disabled={layerCount === 0}
        onChange={(e) => setLayerIds(e.currentTarget.checked ? allLayerIds(keys, bgId) : new Set())}
      />
      <ScrollArea style={{ flex: 1, minHeight: 0 }}>
        <Group gap="sm" align="flex-start">
          {images.map((im) => (
            <PickerCard
              key={im.key}
              image={im}
              isBackground={im.key === bgId}
              isLayer={im.key !== bgId && layerIds.has(im.key)}
              include={!excluded.has(im.key)}
              onBackground={() => {
                setBgId(im.key);
                setLayerIds((s) => toggle(s, im.key, false));
              }}
              onLayer={(on) => setLayerIds((s) => toggle(s, im.key, on))}
              onInclude={(on) => setExcluded((s) => toggle(s, im.key, !on))}
              onMarkup={onMarkup}
            />
          ))}
        </Group>
      </ScrollArea>
      <Group justify="flex-end">
        <Button variant="default" onClick={onSkip}>Skip</Button>
        <Button onClick={start} disabled={picked.length === 0 || waiting} loading={waiting && picked.length > 0}>
          Start
        </Button>
      </Group>
    </Stack>
  );
}

/** A picture chosen in Add images: one of the puzzle's, with its mark-up if that was kept. */
export type OverlayAdd = { label: string; url: string; marks?: MediaMark[] };

/** Add images, once the overlay is open: tick any of the puzzle's pictures as layers (a picture
 *  already in the overlay can be added again), and choose or drop pictures from the computer.
 *  The ticked pictures come first, in strip order, then the files in list order. */
export function OverlayAddPicker({ images, onAdd, onCancel }: {
  images: PickerImage[];
  onAdd: (chosen: OverlayAdd[], files: File[]) => void;
  onCancel: () => void;
}) {
  const [layerIds, setLayerIds] = useState<Set<string>>(() => new Set());
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const [markup, setMarkup] = useState<Map<string, MarkupInfo>>(() => new Map());
  const computer = useComputerPictures();

  const onMarkup = useCallback((id: string, info: MarkupInfo) => {
    setMarkup((m) => new Map(m).set(id, info));
  }, []);
  const toggle = (set: Set<string>, id: string, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(id);
    else next.delete(id);
    return next;
  };

  const picked = images.filter((im) => layerIds.has(im.key));
  const waiting = picked.some((im) => !markup.get(im.key)?.settled);
  const keys = images.map((im) => im.key);
  const selectAll = selectAllState(keys, null, layerIds);
  const count = picked.length + computer.chosenFiles.length;

  const add = () => {
    onAdd(picked.map((im) => {
      const marks = markup.get(im.key)?.marks ?? [];
      return { label: im.label, url: im.url, ...(marks.length > 0 && !excluded.has(im.key) ? { marks } : {}) };
    }), computer.chosenFiles);
  };

  return (
    <Stack style={{ minHeight: 0 }}>
      <Text size="sm">
        {images.length > 0
          ? "Tick any of the puzzle's pictures to add as layers, or bring pictures from your computer."
          : "Bring pictures from your computer to add as layers."}
      </Text>
      <ComputerPicturesBox
        pictures={computer} busy={false} what="Image"
        note="Or drop files, a folder or a zip here. They stay in this overlay; they are not added to the puzzle." />
      {images.length > 0 && (
        <Checkbox
          label="Select all"
          checked={selectAll === "all"}
          indeterminate={selectAll === "some"}
          onChange={(e) => setLayerIds(e.currentTarget.checked ? allLayerIds(keys, null) : new Set())}
        />
      )}
      <ScrollArea.Autosize mah="50vh">
        <Group gap="sm" align="flex-start">
          {images.map((im) => (
            <PickerCard
              key={im.key}
              image={im}
              isBackground={false}
              isLayer={layerIds.has(im.key)}
              include={!excluded.has(im.key)}
              onLayer={(on) => setLayerIds((s) => toggle(s, im.key, on))}
              onInclude={(on) => setExcluded((s) => toggle(s, im.key, !on))}
              onMarkup={onMarkup}
            />
          ))}
        </Group>
      </ScrollArea.Autosize>
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>Cancel</Button>
        <Button onClick={add} disabled={count === 0 || waiting || computer.reading}
                loading={waiting && picked.length > 0}>
          {count === 0 ? "Add" : `Add ${count} ${count === 1 ? "image" : "images"}`}
        </Button>
      </Group>
    </Stack>
  );
}
