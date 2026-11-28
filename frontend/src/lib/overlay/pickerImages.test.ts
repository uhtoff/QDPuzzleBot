import { describe, expect, it } from "vitest";
import type { EvidenceItem, PuzzleImage } from "../../types";
import { pickerImages } from "./pickerImages";

const own = (id: number, mediaId: number): PuzzleImage => ({
  id, media_id: mediaId, media_url: `/m/${mediaId}`, source_region_id: null, position: id, caption: null,
});
const ev = (id: number, mediaId: number | null): EvidenceItem => ({
  id, source_puzzle_id: 7, source_puzzle_name: "P", source_sheet_id: null, source_sheet_name: null,
  source_region_id: null, source_region_name: null, target_puzzle_id: null, target_puzzle_name: null,
  note: "", media_id: mediaId, media_url: mediaId == null ? null : `/m/${mediaId}`, created_at: null,
});

describe("pickerImages", () => {
  it("offers the puzzle's own images, then its evidence images, each numbered in its own run", () => {
    const out = pickerImages([own(1, 101), own(2, 102)], [ev(1, 201), ev(2, 202)]);
    expect(out.map((p) => [p.key, p.label, p.mediaId, p.url])).toEqual([
      ["puzzle-1", "Puzzle image 1", 101, "/m/101"],
      ["puzzle-2", "Puzzle image 2", 102, "/m/102"],
      // An own image and an evidence item can share a row id: the keys must not.
      ["evidence-1", "Evidence image 1", 201, "/m/201"],
      ["evidence-2", "Evidence image 2", 202, "/m/202"],
    ]);
  });

  it("leaves out evidence that has no image, without a gap in the numbering", () => {
    const out = pickerImages([], [ev(5, null), ev(6, 206)]);
    expect(out.map((p) => [p.key, p.label])).toEqual([["evidence-6", "Evidence image 1"]]);
  });
});
