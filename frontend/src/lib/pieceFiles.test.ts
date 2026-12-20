import { zipSync } from "fflate";
import { describe, expect, it } from "vitest";
import { filesFromZip, isImageName, naturalCompare, uploadPieceFiles } from "./pieceFiles";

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
