/** Choose pictures to add as jigsaw pieces: a card per picture, each with a tick,
 *  and Select all. Every picture is a candidate (there is no background here). */
import { Button, Card, Checkbox, Group, Image, ScrollArea, SegmentedControl, Stack, Text } from "@mantine/core";
import { useState } from "react";
import { ComputerPicturesBox, useComputerPictures } from "./ComputerPictures";
import type { PickerImage } from "../lib/overlay/pickerImages";
import { allLayerIds, selectAllState } from "../lib/overlay/selectAll";

type Props = {
  images: PickerImage[];
  /** The ticked pictures, in list order, and the ticked files from the computer. */
  onAdd: (chosen: PickerImage[], files: File[], sameWidth: boolean) => void;
  onCancel: () => void;
  /** Make the list's action something other than "Add N pieces" (New jigsaw's Create). With
   *  `allowEmpty`, it can be pressed with nothing ticked, and with no pictures at all. */
  action?: { label: (n: number) => string; allowEmpty?: boolean; busy?: boolean };
  /** The line above the list. */
  intro?: string;
  /** Offer "From your computer" (files, a folder, a zip). */
  fromComputer?: boolean;
  /** Set while the files upload: the controls are held and the progress is shown. */
  busy?: boolean;
  progress?: { done: number; total: number } | null;
};

export function PiecePicker({ images, onAdd, onCancel, action, intro, fromComputer, busy: busyProp, progress }: Props) {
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

  const [sizing, setSizing] = useState<"keep" | "same">("keep");
  const computer = useComputerPictures();
  const { picked, reading, chosenFiles } = computer;
  const count = chosen.length + chosenFiles.length;

  const busy = busyProp === true || action?.busy === true;
  const label = action ? action.label(count)
    : count === 0 ? "Add" : `Add ${count} ${count === 1 ? "piece" : "pieces"}`;
  if (images.length === 0 && !action?.allowEmpty && !fromComputer) {
    return (
      <Stack>
        <Text size="sm">There are no other pictures on this puzzle to use as pieces.</Text>
        <Group justify="flex-end"><Button variant="default" onClick={onCancel}>Close</Button></Group>
      </Stack>
    );
  }
  return (
    <Stack style={{ minHeight: 0 }}>
      <Text size="sm">{intro ?? "Tick the pictures to place on this one as jigsaw pieces."}</Text>
      {action?.allowEmpty && images.length === 0 && picked.length === 0 && <Text size="sm" c="dimmed">There are no pictures on this puzzle yet, so the board will be empty.</Text>}
      {images.length > 0 && <Checkbox label="Select all" checked={all === "all"} indeterminate={all === "some"}
                onChange={(e) => setTicked(e.currentTarget.checked ? allLayerIds(keys, null) : new Set())} />}
      {fromComputer && (
        <ComputerPicturesBox
          pictures={computer} busy={busy} what="Piece"
          note="Or drop files, a folder or a zip here. They are used as pieces only; they are not added to the puzzle." />
      )}
      {progress && <Text size="sm" role="status">Uploading {Math.min(progress.done + 1, progress.total)} of {progress.total}…</Text>}
      <SegmentedControl aria-label="Piece sizes" value={sizing} onChange={(v) => setSizing(v as "keep" | "same")}
                        disabled={busy} data={[{ value: "keep", label: "Keep their sizes" }, { value: "same", label: "Same width for all" }]} />
      <ScrollArea.Autosize mah="60vh">
        <Group gap="sm" align="flex-start">
          {images.map((im) => (
            <Card key={im.key} withBorder padding="xs" w={180}>
              <Stack gap={6}>
                <Image src={im.url} alt="" h={120} flex="none" fit="contain" radius="sm" />
                <Checkbox label={im.label} checked={ticked.has(im.key)}
                          onChange={(e) => tick(im.key, e.currentTarget.checked)} />
              </Stack>
            </Card>
          ))}
        </Group>
      </ScrollArea.Autosize>
      <Group justify="flex-end">
        <Button variant="default" disabled={busy} onClick={onCancel}>Cancel</Button>
        <Button disabled={busy || reading || (!action?.allowEmpty && count === 0)} onClick={() => onAdd(chosen, chosenFiles, sizing === "same")}>
          {label}
        </Button>
      </Group>
    </Stack>
  );
}
