/** The overlay's first step when the puzzle has images: pick one as the
 *  background and tick any as layers. An image with mark-up offers
 *  "Include mark-up" (ticked by default), whichever role it gets. */
import { Button, Card, Checkbox, Group, Image, Radio, ScrollArea, Stack, Text } from "@mantine/core";
import { useCallback, useEffect, useState } from "react";
import { useMarkup } from "../../api";
import type { MediaMark, PuzzleImage } from "../../types";

export type OverlayStart = { id: string; label: string; url: string; marks?: MediaMark[] }[];

type Props = {
  images: PuzzleImage[];
  onStart: (chosen: OverlayStart) => void;
  onSkip: () => void;
};

const NO_MARKS: MediaMark[] = [];

/** What one image's mark-up query has told us so far. */
type MarkupInfo = { settled: boolean; marks: MediaMark[] };

/** One picker card. Its own component so each image can call useMarkup. */
function PickerCard({
  image, label, isBackground, isLayer, include, onBackground, onLayer, onInclude, onMarkup,
}: {
  image: PuzzleImage;
  label: string;
  isBackground: boolean;
  isLayer: boolean;
  include: boolean;
  onBackground: () => void;
  onLayer: (on: boolean) => void;
  onInclude: (on: boolean) => void;
  onMarkup: (id: number, info: MarkupInfo) => void;
}) {
  const { data, isPending, isError } = useMarkup(image.media_id);
  const settled = !isPending;
  const marks = data ?? NO_MARKS;
  useEffect(() => {
    onMarkup(image.id, { settled, marks });
  }, [image.id, settled, marks, onMarkup]);

  return (
    <Card withBorder padding="xs" w={200}>
      <Stack gap={6}>
        <Image src={image.media_url} alt={label} h={140} fit="contain" radius="sm" />
        <Text size="sm" fw={500}>{label}</Text>
        <Radio label="Background" checked={isBackground} onChange={onBackground} />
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
  const [bgId, setBgId] = useState<number | null>(images[0]?.id ?? null);
  const [layerIds, setLayerIds] = useState<Set<number>>(() => new Set());
  /** Images whose "Include mark-up" was unticked; ticked is the default. */
  const [excluded, setExcluded] = useState<Set<number>>(() => new Set());
  const [markup, setMarkup] = useState<Map<number, MarkupInfo>>(() => new Map());

  const onMarkup = useCallback((id: number, info: MarkupInfo) => {
    setMarkup((m) => new Map(m).set(id, info));
  }, []);

  const toggle = (set: Set<number>, id: number, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(id);
    else next.delete(id);
    return next;
  };

  const labelOf = (i: number) => `Puzzle image ${i + 1}`;
  // Background first, then layers in strip order.
  const picked = [
    ...images.filter((im) => im.id === bgId),
    ...images.filter((im) => im.id !== bgId && layerIds.has(im.id)),
  ];
  const waiting = picked.some((im) => !markup.get(im.id)?.settled);

  const start = () => {
    onStart(picked.map((im) => {
      const marks = markup.get(im.id)?.marks ?? [];
      return {
        id: `puzzle-${im.id}`,
        label: labelOf(images.indexOf(im)),
        url: im.media_url,
        ...(marks.length > 0 && !excluded.has(im.id) ? { marks } : {}),
      };
    }));
  };

  return (
    <Stack style={{ flex: 1, minHeight: 0 }}>
      <Text size="sm">Choose the background, and tick any images to lay over it.</Text>
      <ScrollArea style={{ flex: 1, minHeight: 0 }}>
        <Group gap="sm" align="flex-start">
          {images.map((im, i) => (
            <PickerCard
              key={im.id}
              image={im}
              label={labelOf(i)}
              isBackground={im.id === bgId}
              isLayer={im.id !== bgId && layerIds.has(im.id)}
              include={!excluded.has(im.id)}
              onBackground={() => {
                setBgId(im.id);
                setLayerIds((s) => toggle(s, im.id, false));
              }}
              onLayer={(on) => setLayerIds((s) => toggle(s, im.id, on))}
              onInclude={(on) => setExcluded((s) => toggle(s, im.id, !on))}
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
