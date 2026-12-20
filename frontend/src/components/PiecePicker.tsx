/** Choose pictures to add as jigsaw pieces: a card per picture, each with a tick,
 *  and Select all. Every picture is a candidate (there is no background here). */
import { Button, Card, Checkbox, Group, Image, ScrollArea, Stack, Text } from "@mantine/core";
import { useState } from "react";
import type { PickerImage } from "../lib/overlay/pickerImages";
import { allLayerIds, selectAllState } from "../lib/overlay/selectAll";

type Props = {
  images: PickerImage[];
  /** The ticked pictures, in list order. */
  onAdd: (chosen: PickerImage[]) => void;
  onCancel: () => void;
};

export function PiecePicker({ images, onAdd, onCancel }: Props) {
  const [ticked, setTicked] = useState<Set<string>>(() => new Set());
  const keys = images.map((im) => im.key);
  const all = selectAllState(keys, null, ticked);
  const chosen = images.filter((im) => ticked.has(im.key));
  const tick = (key: string, on: boolean) => setTicked((s) => {
    const next = new Set(s);
    if (on) next.add(key);
    else next.delete(key);
    return next;
  });

  if (images.length === 0) {
    return (
      <Stack>
        <Text size="sm">There are no other pictures on this puzzle to use as pieces.</Text>
        <Group justify="flex-end"><Button variant="default" onClick={onCancel}>Close</Button></Group>
      </Stack>
    );
  }
  return (
    <Stack style={{ minHeight: 0 }}>
      <Text size="sm">Tick the pictures to place on this one as jigsaw pieces.</Text>
      <Checkbox label="Select all" checked={all === "all"} indeterminate={all === "some"}
                onChange={(e) => setTicked(e.currentTarget.checked ? allLayerIds(keys, null) : new Set())} />
      <ScrollArea.Autosize mah="60vh">
        <Group gap="sm" align="flex-start">
          {images.map((im) => (
            <Card key={im.key} withBorder padding="xs" w={180}>
              <Stack gap={6}>
                <Image src={im.url} alt="" h={120} fit="contain" radius="sm" />
                <Checkbox label={im.label} checked={ticked.has(im.key)}
                          onChange={(e) => tick(im.key, e.currentTarget.checked)} />
              </Stack>
            </Card>
          ))}
        </Group>
      </ScrollArea.Autosize>
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>Cancel</Button>
        <Button disabled={chosen.length === 0} onClick={() => onAdd(chosen)}>
          {chosen.length === 0 ? "Add" : `Add ${chosen.length} ${chosen.length === 1 ? "piece" : "pieces"}`}
        </Button>
      </Group>
    </Stack>
  );
}
