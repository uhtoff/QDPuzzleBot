/** Choose pictures to add as jigsaw pieces: a card per picture, each with a tick,
 *  and Select all. Every picture is a candidate (there is no background here). */
import { Box, Button, Card, Checkbox, Group, Image, ScrollArea, Stack, Text } from "@mantine/core";
import { useEffect, useRef, useState } from "react";
import { dedupeFiles, expandFile, fileKey, filesFromDrop, pathOf, sortedImages } from "../lib/pieceFiles";
import { notifyError } from "../util";
import type { PickerImage } from "../lib/overlay/pickerImages";
import { allLayerIds, selectAllState } from "../lib/overlay/selectAll";

type Props = {
  images: PickerImage[];
  /** The ticked pictures, in list order, and the ticked files from the computer. */
  onAdd: (chosen: PickerImage[], files: File[]) => void;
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

type Picked = { id: number; file: File; url: string };
let pickedId = 0;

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

  // Files from the computer: listed with a small preview and ticked as they arrive.
  const [picked, setPicked] = useState<Picked[]>([]);
  const [off, setOff] = useState<Set<number>>(() => new Set());
  const [reading, setReading] = useState(false);
  const [over, setOver] = useState(false);
  const urls = useRef<string[]>([]);
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), []);
  const filesIn = useRef<HTMLInputElement>(null);
  const dirIn = useRef<HTMLInputElement>(null);
  const zipIn = useRef<HTMLInputElement>(null);
  const take = async (read: () => Promise<File[]>) => {
    setReading(true);
    try {
      const files = await read();
      // Not twice: the same picture picked again (or in two places) is listed once.
      setPicked((p) => {
        const fresh = dedupeFiles(files, new Set(p.map((q) => fileKey(q.file)))).map((file) => {
          const url = URL.createObjectURL(file);
          urls.current.push(url);
          return { id: ++pickedId, file, url };
        });
        return fresh.length ? [...p, ...fresh] : p;
      });
    } catch (err) {
      notifyError(err);
    } finally {
      setReading(false);
    }
  };
  const fromInput = (e: React.ChangeEvent<HTMLInputElement>, mode: "files" | "folder" | "zip") => {
    const list = [...(e.currentTarget.files ?? [])];
    e.currentTarget.value = "";
    void take(async () => {
      // Zips are opened whichever way they came, folder included.
      if (mode === "files") return sortedImages(list);
      return sortedImages((await Promise.all(list.map(expandFile))).flat());
    });
  };
  const chosenFiles = picked.filter((f) => !off.has(f.id)).map((f) => f.file);
  const count = chosen.length + chosenFiles.length;

  const busy = busyProp === true || action?.busy === true;
  const locked = busy || reading;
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
        <Box
          data-testid="piece-drop" p="sm"
          onDragOver={(e) => { if (!locked) { e.preventDefault(); setOver(true); } }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            if (locked) return;
            const items = e.dataTransfer.items;
            void take(() => filesFromDrop(items));
          }}
          style={{ border: `2px dashed var(--mantine-color-${over ? "blue-5" : "gray-5"})`, borderRadius: 8 }}
        >
          <Stack gap="xs">
            <Text size="sm" fw={500}>From your computer</Text>
            <Group gap="xs">
              <Button variant="default" size="xs" disabled={locked} onClick={() => filesIn.current?.click()}>Choose files…</Button>
              <Button variant="default" size="xs" disabled={locked} onClick={() => dirIn.current?.click()}>Choose a folder…</Button>
              <Button variant="default" size="xs" disabled={locked} onClick={() => zipIn.current?.click()}>Choose a zip…</Button>
            </Group>
            <Text size="xs" c="dimmed">Or drop files, a folder or a zip here. They are used as pieces only; they are not added to the puzzle.</Text>
            <input ref={filesIn} type="file" multiple accept="image/png,image/jpeg,image/gif,image/webp" hidden
                   aria-label="Piece files" onChange={(e) => fromInput(e, "files")} />
            <input ref={dirIn} type="file" hidden aria-label="Piece folder" onChange={(e) => fromInput(e, "folder")}
                   {...{ webkitdirectory: "", directory: "" }} />
            <input ref={zipIn} type="file" accept=".zip,application/zip" multiple hidden aria-label="Piece zip"
                   onChange={(e) => fromInput(e, "zip")} />
            {reading && <Text size="xs" c="dimmed">Reading…</Text>}
            {picked.length > 0 && (
              <ScrollArea.Autosize mah={220}>
                <Group gap="xs" align="flex-start">
                  {picked.map((f) => (
                    <Card key={f.id} withBorder padding={6} w={110}>
                      <Stack gap={4}>
                        <Image src={f.url} alt="" h={60} fit="contain" radius="sm" />
                        <Checkbox size="xs" label={f.file.name} title={pathOf(f.file)} disabled={busy}
                                  styles={{ label: { overflowWrap: "anywhere" } }}
                                  checked={!off.has(f.id)}
                                  onChange={(e) => setOff((o) => {
                                    const next = new Set(o);
                                    if (e.currentTarget.checked) next.delete(f.id);
                                    else next.add(f.id);
                                    return next;
                                  })} />
                      </Stack>
                    </Card>
                  ))}
                </Group>
              </ScrollArea.Autosize>
            )}
          </Stack>
        </Box>
      )}
      {progress && <Text size="sm" role="status">Uploading {Math.min(progress.done + 1, progress.total)} of {progress.total}…</Text>}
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
        <Button variant="default" disabled={busy} onClick={onCancel}>Cancel</Button>
        <Button disabled={busy || reading || (!action?.allowEmpty && count === 0)} onClick={() => onAdd(chosen, chosenFiles)}>
          {label}
        </Button>
      </Group>
    </Stack>
  );
}
