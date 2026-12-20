/** Uploading pieces chosen from the computer: each is a media row of its own, not attached to
 *  the puzzle (its piece mark is what keeps it). Natural sizes are read from the File first, so
 *  the layout needs no refetch; files over the upload limit or that will not decode are skipped. */
import { useCallback } from "react";
import { useUploadMaxBytes, useUploadMedia } from "../api";
import { uploadPieceFiles } from "../lib/pieceFiles";
import { notifyError } from "../util";

export type UploadedPiece = { file: File; mediaId: number; size: { w: number; h: number } };

async function fileSize(f: File): Promise<{ w: number; h: number } | null> {
  try {
    const bmp = await createImageBitmap(f);
    const s = { w: bmp.width, h: bmp.height };
    bmp.close();
    return s.w > 0 && s.h > 0 ? s : null;
  } catch {
    return null;
  }
}

/** One toast naming everything that was left out. */
export function notifySkipped(skipped: string[]) {
  if (skipped.length === 0) return;
  notifyError(skipped.length === 1
    ? `${skipped[0]} couldn't be added as a piece.`
    : `${skipped.length} files couldn't be added as pieces: ${skipped.join(", ")}.`);
}

export function usePieceUploads(uid: string) {
  const { mutateAsync: upload } = useUploadMedia(uid);
  const maxBytes = useUploadMaxBytes();
  return useCallback(async (files: File[], onProgress: (done: number, total: number) => void) => {
    const sizes = new Map<File, { w: number; h: number }>();
    onProgress(0, files.length);
    const r = await uploadPieceFiles(files, async (f) => {
      if (maxBytes != null && f.size > maxBytes) throw new Error("too large");
      const s = await fileSize(f);
      if (!s) throw new Error("not a picture");
      const media = await upload(f);
      sizes.set(f, s);
      return media;
    }, onProgress);
    notifySkipped(r.skipped);
    return r.uploaded.map((u): UploadedPiece => ({ ...u, size: sizes.get(u.file) as { w: number; h: number } }));
  }, [upload, maxBytes]);
}
