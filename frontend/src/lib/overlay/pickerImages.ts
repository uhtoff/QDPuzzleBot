/** What the overlay's picker offers: the puzzle's own images, then the images
 *  on its evidence — the same two runs as the puzzle's image strip. */
import type { EvidenceItem, PuzzleImage } from "../../types";
import { evidenceSourceLabel } from "../stripItems";

export type PickerImage = {
  /** Unique across both runs; also the editor's layer id. */
  key: string;
  label: string;
  mediaId: number;
  url: string;
};

export function pickerImages(
  own: PuzzleImage[], evidence: EvidenceItem[], puzzleId: number,
): PickerImage[] {
  const ownItems = own.map((im, i) => ({
    key: `puzzle-${im.id}`, label: `Puzzle image ${i + 1}`, mediaId: im.media_id, url: im.media_url,
  }));
  // Pieces attached from another puzzle are named by their source; only the
  // ones taken from here are numbered.
  let taken = 0;
  const evItems = evidence
    .filter((e) => e.media_id != null && e.media_url != null)
    .map((e) => ({
      key: `evidence-${e.id}`,
      label: e.source_puzzle_id !== puzzleId
        ? `Evidence from ${evidenceSourceLabel(e)}`
        : `Evidence image ${++taken}`,
      mediaId: e.media_id as number,
      url: e.media_url as string,
    }));
  return [...ownItems, ...evItems];
}
