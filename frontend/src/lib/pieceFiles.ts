// Pieces from the user's computer: picking out the images from files, a folder, a drop or a zip,
// putting them in natural filename order, and uploading them a few at a time.
import { unzip } from "fflate";

const IMAGE_TYPES: Record<string, string> = {
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", webp: "image/webp",
};

/** `piece2` before `piece10`, folder by folder. */
export function naturalCompare(a: string, b: string): number {
  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
}

const extOf = (name: string) => /\.([a-z0-9]+)$/i.exec(name)?.[1].toLowerCase() ?? "";

/** A picture the upload takes, by name: not in `__MACOSX/`, not a dotfile. */
export function isImageName(name: string): boolean {
  const parts = name.split("/");
  if (parts.includes("__MACOSX") || parts.some((p) => p.startsWith("."))) return false;
  return extOf(name) in IMAGE_TYPES;
}

/** Where a file sits (its folder path when it came from a folder or a zip), else its name. */
export const pathOf = (f: File): string => f.webkitRelativePath || f.name;

/** The same picture picked twice: same path (or name), size and modified time. */
export const fileKey = (f: File): string => `${pathOf(f)}|${f.size}|${f.lastModified}`;

/** The files without repeats, first one kept. */
export function dedupeFiles(files: File[], seen: Set<string> = new Set()): File[] {
  return files.filter((f) => {
    const k = fileKey(f);
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

/** The files, images only, without repeats, in natural order of their paths. */
export function sortedImages(files: File[]): File[] {
  return dedupeFiles(files.filter((f) => isImageName(pathOf(f)))).sort((a, b) => naturalCompare(pathOf(a), pathOf(b)));
}

export const ZIP_MAX_PICTURES = 200;
export const ZIP_MAX_BYTES = 300 * 1024 * 1024;
export const ZIP_TOO_BIG = "That zip is too big — at most 200 pictures / 300 MB.";

function withPath(data: Uint8Array<ArrayBuffer>, path: string): File {
  const name = path.split("/").pop() ?? path;
  const f = new File([data], name, { type: IMAGE_TYPES[extOf(name)] });
  Object.defineProperty(f, "webkitRelativePath", { value: path });
  return f;
}

/** The pictures inside a zip, as Files, in natural order of their full paths. */
export function filesFromZip(
  data: Uint8Array, { maxEntries = ZIP_MAX_PICTURES, maxBytes = ZIP_MAX_BYTES }: { maxEntries?: number; maxBytes?: number } = {},
): Promise<File[]> {
  return new Promise((done, fail) => {
    // Judged from the zip's directory, before anything is inflated.
    let count = 0, total = 0, tooBig = false;
    const filter = (e: { name: string; originalSize: number }) => {
      if (!isImageName(e.name)) return false;
      count++;
      total += e.originalSize;
      if (count > maxEntries || total > maxBytes) tooBig = true;
      return !tooBig;
    };
    unzip(data, { filter }, (err, out) => {
      if (tooBig) return fail(new Error(ZIP_TOO_BIG));
      if (err) return fail(err);
      done(sortedImages(Object.entries(out).map(([path, bytes]) => withPath(new Uint8Array(bytes), path))));
    });
  });
}

export const isZipName = (name: string) => extOf(name) === "zip";

/** Pictures from a zip File, or the file itself when it is a picture; anything else is nothing. */
export async function expandFile(f: File): Promise<File[]> {
  if (isZipName(f.name)) return filesFromZip(new Uint8Array(await f.arrayBuffer()));
  return isImageName(pathOf(f)) ? [f] : [];
}

type Entry = FileSystemEntry & Partial<FileSystemFileEntry & FileSystemDirectoryEntry>;

async function walk(entry: Entry, dir: string): Promise<File[]> {
  if (entry.isFile) {
    const f = await new Promise<File>((ok, no) => (entry as FileSystemFileEntry).file(ok, no));
    const path = dir + f.name;
    if (isZipName(f.name)) return filesFromZip(new Uint8Array(await f.arrayBuffer()));
    return isImageName(path) ? [withPath(new Uint8Array(await f.arrayBuffer()), path)] : [];
  }
  if (!entry.isDirectory) return [];
  const reader = (entry as FileSystemDirectoryEntry).createReader();
  const children: FileSystemEntry[] = [];
  // readEntries hands back a batch at a time, until an empty one.
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((ok, no) => reader.readEntries(ok, no));
    if (batch.length === 0) break;
    children.push(...batch);
  }
  const nested = await Promise.all(children.map((c) => walk(c as Entry, `${dir}${entry.name}/`)));
  return nested.flat();
}

/** Files and folders dropped in (a folder is read through, a zip unzipped), in natural order. */
export async function filesFromDrop(items: DataTransferItemList): Promise<File[]> {
  // The entries must be taken now: the list is emptied once the drop handler returns.
  const entries = [...items].flatMap((it) => (it.kind === "file" ? [it.webkitGetAsEntry() as Entry | null] : []));
  const found = await Promise.all(entries.map((e) => (e ? walk(e, "") : Promise.resolve([]))));
  return sortedImages(found.flat());
}

/** Upload with a few at a time. Results come back in input order; a file whose upload throws
 *  is skipped and named. `onProgress` is called as each one finishes, whichever way. */
export async function uploadPieceFiles(
  files: File[],
  upload: (f: File) => Promise<{ id: number }>,
  onProgress: (done: number, total: number) => void,
): Promise<{ uploaded: { file: File; mediaId: number }[]; skipped: string[] }> {
  const results: ({ id: number } | null)[] = new Array(files.length).fill(null);
  let next = 0, done = 0;
  const worker = async () => {
    while (next < files.length) {
      const i = next++;
      try { results[i] = await upload(files[i]); } catch { results[i] = null; }
      onProgress(++done, files.length);
    }
  };
  await Promise.all(Array.from({ length: Math.min(3, files.length) }, worker));
  return {
    uploaded: files.flatMap((file, i) => { const r = results[i]; return r ? [{ file, mediaId: r.id }] : []; }),
    skipped: files.filter((_, i) => results[i] == null).map((f) => f.name),
  };
}
