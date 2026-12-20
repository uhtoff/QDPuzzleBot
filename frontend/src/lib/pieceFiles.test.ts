import { zipSync } from "fflate";
import { describe, expect, it } from "vitest";
import { filesFromDrop, filesFromZip, isImageName, naturalCompare, sortedImages, uploadPieceFiles } from "./pieceFiles";

const bytes = (s: string) => new TextEncoder().encode(s);
const file = (name: string) => new File([name], name, { type: "image/png" });

describe("naturalCompare", () => {
  it("puts piece2 before piece10, and orders folder paths part by part", () => {
    expect(["piece10.png", "piece2.png", "piece1.png"].sort(naturalCompare)).toEqual(["piece1.png", "piece2.png", "piece10.png"]);
    expect(["b/piece1.png", "a/piece10.png", "a/piece2.png"].sort(naturalCompare)).toEqual(["a/piece2.png", "a/piece10.png", "b/piece1.png"]);
  });
});

describe("isImageName", () => {
  it("keeps images in any case, in folders; drops junk, dotfiles and other types", () => {
    expect(isImageName("a/b.PNG")).toBe(true);
    for (const n of ["x.jpg", "x.jpeg", "x.gif", "x.webp", "dir/x.Jpeg"]) expect(isImageName(n)).toBe(true);
    for (const n of ["__MACOSX/._a.png", "__MACOSX/a.png", ".DS_Store", "notes.txt", "a/.hidden.png", "a.png.txt", "png"]) expect(isImageName(n)).toBe(false);
  });
});

describe("filesFromZip", () => {
  it("returns the images only, as File objects, in natural order of their full paths", async () => {
    const zip = zipSync({
      "pieces/piece10.png": bytes("ten"), "pieces/piece2.png": bytes("two"), "pieces/piece1.png": bytes("one"),
      "__MACOSX/pieces/._piece1.png": bytes("junk"), "pieces/notes.txt": bytes("hi"), "pieces/.DS_Store": bytes("x"),
    });
    const files = await filesFromZip(zip);
    expect(files.map((f) => f.name)).toEqual(["piece1.png", "piece2.png", "piece10.png"]);
    expect(await files[1].text()).toBe("two");
    expect(files[0].type).toBe("image/png");
  });
});

describe("uploadPieceFiles", () => {
  it("uploads all, keeps input order, names the failed one, and reports progress up to the total", async () => {
    const files = ["a.png", "b.png", "c.png", "d.png", "e.png"].map(file);
    const progress: [number, number][] = [];
    // Later files finish first, so completion order differs from input order.
    const upload = async (f: File) => {
      await new Promise((r) => setTimeout(r, (5 - files.indexOf(f)) * 5));
      if (f.name === "c.png") throw new Error("refused");
      return { id: 100 + files.indexOf(f) };
    };
    const r = await uploadPieceFiles(files, upload, (d, t) => progress.push([d, t]));
    expect(r.uploaded.map((u) => [u.file.name, u.mediaId])).toEqual([["a.png", 100], ["b.png", 101], ["d.png", 103], ["e.png", 104]]);
    expect(r.skipped).toEqual(["c.png"]);
    expect(progress[progress.length - 1]).toEqual([5, 5]);
    expect(progress.map((p) => p[0])).toEqual([1, 2, 3, 4, 5]);
  });
  it("never has more than three uploads in flight", async () => {
    let now = 0, peak = 0;
    const files = Array.from({ length: 9 }, (_, i) => file(`p${i}.png`));
    await uploadPieceFiles(files, async () => {
      peak = Math.max(peak, ++now);
      await new Promise((r) => setTimeout(r, 5));
      now--;
      return { id: 1 };
    }, () => {});
    expect(peak).toBe(3);
  });
});

describe("zip limits and repeats", () => {
  it("refuses a zip with more than 200 pictures, adding nothing", async () => {
    const entries: Record<string, Uint8Array> = {};
    for (let i = 0; i < 201; i++) entries[`p${i}.png`] = bytes("x");
    await expect(filesFromZip(zipSync(entries))).rejects.toThrow("That zip is too big — at most 200 pictures / 300 MB.");
    delete entries["p200.png"];
    expect(await filesFromZip(zipSync(entries))).toHaveLength(200);
  });
  it("refuses a zip whose pictures inflate past 300 MB, judged before inflating", async () => {
    const big = new Uint8Array(160 * 1024 * 1024);
    // Stored, not deflated: building it is quick, and the directory carries the sizes.
    await expect(filesFromZip(zipSync({ "a.png": big, "b.png": big }, { level: 0 }))).rejects.toThrow(/too big/);
  }, 30000);
  it("lists the same picture once (path, size, modified time)", () => {
    const a = new File(["abc"], "a.png", { lastModified: 5 });
    const same = new File(["abc"], "a.png", { lastModified: 5 });
    const later = new File(["abc"], "a.png", { lastModified: 6 });
    expect(sortedImages([a, same, later])).toEqual([a, later]);
  });
});

// Hand-built entries, as the browser's drop hands them over.
const fileEntry = (name: string, data: Uint8Array | string): FileSystemEntry => ({
  isFile: true, isDirectory: false, name,
  file: (ok: (f: File) => void) => ok(new File([data as BlobPart], name)),
}) as unknown as FileSystemEntry;
const dirEntry = (name: string, ...batches: FileSystemEntry[][]): FileSystemEntry => ({
  isFile: false, isDirectory: true, name,
  createReader: () => { const left = [...batches]; return { readEntries: (ok: (e: FileSystemEntry[]) => void) => ok(left.shift() ?? []) }; },
}) as unknown as FileSystemEntry;
const drop = (...entries: FileSystemEntry[]) =>
  entries.map((e) => ({ kind: "file", webkitGetAsEntry: () => e })) as unknown as DataTransferItemList;

describe("filesFromDrop", () => {
  it("reads nested folders, every readEntries batch, a zip inside, and skips junk, in natural order", async () => {
    const zip = zipSync({ "z/zip10.png": bytes("z10"), "z/zip2.png": bytes("z2"), "z/readme.txt": bytes("t") });
    const top = dirEntry("set",
      [fileEntry("piece10.png", "p10"), dirEntry("sub", [fileEntry("deep.png", "d")], [fileEntry("deep2.PNG", "d2")])],
      [fileEntry("piece2.png", "p2"), fileEntry(".DS_Store", "x"), fileEntry("notes.txt", "n"), fileEntry("more.zip", zip)],
    );
    const files = await filesFromDrop(drop(top));
    expect(files.map((f) => f.name)).toEqual(["piece2.png", "piece10.png", "deep.png", "deep2.PNG", "zip2.png", "zip10.png"]);
    expect(await files[0].text()).toBe("p2");
  });
});
