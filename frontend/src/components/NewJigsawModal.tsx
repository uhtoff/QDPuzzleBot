/** New jigsaw: a plain coloured board, added to the puzzle as an image, with the ticked
 *  pictures placed on it as pieces, then opened in mark-up. */
import { useRef, useState } from "react";
import { ColorSwatch, Group, Modal, Stack, Text, UnstyledButton } from "@mantine/core";
import { useQueryClient } from "@tanstack/react-query";
import { createMarkRequest, updateCaptionRequest, useAttachPuzzleImage, useUploadMedia } from "../api";
import { BOARD_COLOURS, boardLayout, naturalSize } from "../lib/jigsawBoard";
import type { PickerImage } from "../lib/overlay/pickerImages";
import { notifyError } from "../util";
import { PiecePicker } from "./PiecePicker";

export const JIGSAW_CAPTION = "Jigsaw";

type Props = {
  opened: boolean;
  onClose: () => void;
  puzzleId: number;
  uid: string;
  images: PickerImage[];
  /** The board's media id, once it exists (also after a part-way failure). */
  onCreated: (mediaId: number) => void;
};

function drawBoard(w: number, h: number, colour: string): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return Promise.reject(new Error("This browser can't draw the board."));
  ctx.fillStyle = colour;
  ctx.fillRect(0, 0, w, h);
  return new Promise((done, fail) => canvas.toBlob(
    (b) => (b ? done(b) : fail(new Error("The board couldn't be drawn."))), "image/png"));
}

export function NewJigsawModal({ opened, onClose, puzzleId, uid, images, onCreated }: Props) {
  const qc = useQueryClient();
  const { mutateAsync: upload } = useUploadMedia(uid);
  const { mutateAsync: attach } = useAttachPuzzleImage(puzzleId);
  const [colour, setColour] = useState<string>(BOARD_COLOURS[2].value);
  const [busy, setBusy] = useState(false);
  // A ref too: a second click before the re-render must not start a second board.
  const running = useRef(false);

  const create = async (chosen: PickerImage[]) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    let boardId: number | null = null;
    try {
      const sizes = await Promise.all(chosen.map((c) => naturalSize(c.url)));
      const ok = chosen.flatMap((c, i) => (sizes[i] ? [{ c, s: sizes[i] as { w: number; h: number } }] : []));
      const skipped = chosen.length - ok.length;
      if (skipped > 0) {
        notifyError(skipped === 1
          ? "One picture couldn't be loaded, so it wasn't added."
          : `${skipped} pictures couldn't be loaded, so they weren't added.`);
      }
      const { boardW, boardH, placed } = boardLayout(ok.map((o) => o.s));
      const blob = await drawBoard(boardW, boardH, colour);
      const media = await upload(new File([blob], "jigsaw.png", { type: "image/png" }));
      boardId = media.id;
      await attach(media.id);
      await updateCaptionRequest(media.id, JIGSAW_CAPTION);
      qc.invalidateQueries({ queryKey: ["puzzle-images"] });
      let failed = 0;
      for (let i = 0; i < ok.length; i++) {
        const { c, s } = ok[i];
        const ar = Math.min(100, Math.max(0.01, Math.round((s.h / s.w) * 10000) / 10000));
        const p = placed[i];
        try {
          await createMarkRequest(media.id, {
            kind: "piece", points: [[Math.round(p.cx * 10000) / 10000, Math.round(p.cy * 10000) / 10000]],
            media: c.mediaId, w: Math.round(p.w * 10000) / 10000, ar, rot: 0, locked: false,
          }, {});
        } catch {
          failed++;
        }
      }
      if (failed > 0) {
        notifyError(failed === 1 ? "One piece couldn't be added to the board."
          : `${failed} pieces couldn't be added to the board.`);
      }
    } catch (err) {
      notifyError(err);
    } finally {
      running.current = false;
      setBusy(false);
    }
    // Whatever was made is opened, so a part-made jigsaw is not left orphaned out of sight.
    if (boardId != null) {
      onClose();
      onCreated(boardId);
    }
  };

  return (
    <Modal opened={opened} onClose={() => { if (!busy) onClose(); }} title="New jigsaw" size="lg"
           closeOnClickOutside={!busy} closeOnEscape={!busy} withCloseButton={!busy}>
      <Stack>
        <div>
          <Text size="sm" mb={6}>Board colour</Text>
          <Group gap="xs" role="radiogroup" aria-label="Board colour">
            {BOARD_COLOURS.map((c) => (
              <UnstyledButton key={c.value} role="radio" aria-checked={colour === c.value} aria-label={c.name}
                              title={c.name} disabled={busy} onClick={() => setColour(c.value)}>
                <ColorSwatch color={c.value} size={32}
                             style={{ outline: colour === c.value ? "2px solid var(--mantine-primary-color-filled)" : "1px solid var(--mantine-color-gray-5)", outlineOffset: 2 }} />
              </UnstyledButton>
            ))}
          </Group>
        </div>
        <PiecePicker images={images} onAdd={(chosen) => void create(chosen)} onCancel={onClose}
                     intro="Tick the pictures to start on the board as jigsaw pieces."
                     action={{ label: (n) => (busy ? "Creating…" : n === 0 ? "Create" : `Create with ${n} ${n === 1 ? "piece" : "pieces"}`), allowEmpty: true, busy }} />
      </Stack>
    </Modal>
  );
}
