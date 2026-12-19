import { describe, expect, it } from "vitest";
import type { EvidenceItem, PuzzleImage } from "../../types";
import { pickerImages } from "./pickerImages";

const own = (id: number, mediaId: number): PuzzleImage => ({
  id, media_id: mediaId, media_url: `/m/${mediaId}`, source_region_id: null, position: id, caption: null,
});
const ev = (
  id: number, mediaId: number | null, sourceId = 7, sourceName = "P",
): EvidenceItem => ({
  id, source_puzzle_id: sourceId, source_puzzle_name: sourceName, source_sheet_id: null, source_sheet_name: null,
  source_region_id: null, source_region_name: null, target_puzzle_id: null, target_puzzle_name: null,
  note: "", media_id: mediaId, media_url: mediaId == null ? null : `/m/${mediaId}`, created_at: null, used: null,
});

describe("pickerImages", () => {
  it("offers the puzzle's own images, then its evidence images, each numbered in its own run", () => {
    const out = pickerImages([own(1, 101), own(2, 102)], [ev(1, 201), ev(2, 202)], 7);
    expect(out.map((p) => [p.key, p.label, p.mediaId, p.url])).toEqual([
      ["puzzle-1", "Puzzle image 1", 101, "/m/101"],
      ["puzzle-2", "Puzzle image 2", 102, "/m/102"],
      // An own image and an evidence item can share a row id: the keys must not.
      ["evidence-1", "Evidence image 1", 201, "/m/201"],
      ["evidence-2", "Evidence image 2", 202, "/m/202"],
    ]);
  });

  it("leaves out evidence that has no image, without a gap in the numbering", () => {
    const out = pickerImages([], [ev(5, null), ev(6, 206)], 7);
    expect(out.map((p) => [p.key, p.label])).toEqual([["evidence-6", "Evidence image 1"]]);
  });

  it("labels attached evidence by its source", () => {
    const out = pickerImages([], [ev(1, 201, 5, "Here"), ev(2, 202, 9, "Feeder Two")], 5);
    expect(out.map((p) => p.label)).toEqual(["Evidence image 1", "Evidence from Feeder Two"]);
  });

  it("numbers only the pieces taken from here, whatever their order", () => {
    const out = pickerImages([], [ev(1, 201, 9, "Feeder Two"), ev(2, 202, 5, "Here"), ev(3, 203, 5, "Here")], 5);
    expect(out.map((p) => p.label)).toEqual(["Evidence from Feeder Two", "Evidence image 1", "Evidence image 2"]);
  });
});
