/** Pictures from the computer, for a picker: files, a folder or a zip, chosen or dropped, each
 *  listed with a small preview and a tick. `useComputerPictures` holds the list; the box shows
 *  it. Nothing is uploaded here: the picker that owns the list decides what happens to them. */
import { Box, Button, Card, Checkbox, Group, Image, ScrollArea, Stack, Text } from "@mantine/core";
import { useEffect, useRef, useState } from "react";
import { dedupeFiles, expandFile, fileKey, filesFromDrop, pathOf, sortedImages } from "../lib/pieceFiles";
import { notifyError } from "../util";

type Picked = { id: number; file: File; url: string };
let pickedId = 0;

export type ComputerPictures = {
  picked: Picked[];
  /** The unticked ones, by id. */
  off: Set<number>;
  setOff: React.Dispatch<React.SetStateAction<Set<number>>>;
  /** Set while a folder or zip is being read. */
  reading: boolean;
  take: (read: () => Promise<File[]>) => Promise<void>;
  /** The ticked files, in list order. */
  chosenFiles: File[];
};

export function useComputerPictures(): ComputerPictures {
  // Listed with a small preview and ticked as they arrive.
  const [picked, setPicked] = useState<Picked[]>([]);
  const [off, setOff] = useState<Set<number>>(() => new Set());
  const [reading, setReading] = useState(false);
  const urls = useRef<string[]>([]);
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), []);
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
  const chosenFiles = picked.filter((f) => !off.has(f.id)).map((f) => f.file);
  return { picked, off, setOff, reading, take, chosenFiles };
}

type Props = {
  pictures: ComputerPictures;
  /** Set while the owner is working (uploading, say): the buttons, the drop and the ticks are held. */
  busy: boolean;
  /** What the pictures are here ("Piece", "Image"): names the hidden inputs and the drop box. */
  what: string;
  /** The line under the buttons, saying what becomes of the pictures. */
  note: string;
};

export function ComputerPicturesBox({ pictures, busy, what, note }: Props) {
  const { picked, off, setOff, reading, take } = pictures;
  const [over, setOver] = useState(false);
  const filesIn = useRef<HTMLInputElement>(null);
  const dirIn = useRef<HTMLInputElement>(null);
  const zipIn = useRef<HTMLInputElement>(null);
  const locked = busy || reading;
  const fromInput = (e: React.ChangeEvent<HTMLInputElement>, mode: "files" | "folder" | "zip") => {
    const list = [...(e.currentTarget.files ?? [])];
    e.currentTarget.value = "";
    void take(async () => {
      // Zips are opened whichever way they came, folder included.
      if (mode === "files") return sortedImages(list);
      return sortedImages((await Promise.all(list.map(expandFile))).flat());
    });
  };
  return (
    <Box
      data-testid={`${what.toLowerCase()}-drop`} p="sm"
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
        <Text size="xs" c="dimmed">{note}</Text>
        <input ref={filesIn} type="file" multiple accept="image/png,image/jpeg,image/gif,image/webp" hidden
               aria-label={`${what} files`} onChange={(e) => fromInput(e, "files")} />
        <input ref={dirIn} type="file" hidden aria-label={`${what} folder`} onChange={(e) => fromInput(e, "folder")}
               {...{ webkitdirectory: "", directory: "" }} />
        <input ref={zipIn} type="file" accept=".zip,application/zip" multiple hidden aria-label={`${what} zip`}
               onChange={(e) => fromInput(e, "zip")} />
        {reading && <Text size="xs" c="dimmed">Reading…</Text>}
        {picked.length > 0 && (
          <ScrollArea.Autosize mah={220}>
            <Group gap="xs" align="flex-start">
              {picked.map((f) => (
                <Card key={f.id} withBorder padding={6} w={110}>
                  <Stack gap={4}>
                    <Image src={f.url} alt="" h={60} flex="none" fit="contain" radius="sm" />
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
  );
}
