/** What the overlay's picker offers: the puzzle's own images, then the images
 *  on its evidence — the same two runs as the puzzle's image strip. */
import type { EvidenceItem, PuzzleImage } from "../../types";

export type PickerImage = {
  /** Unique across both runs; also the editor's layer id. */
  key: string;
  label: string;
  mediaId: number;
  url: string;
};

export function pickerImages(own: PuzzleImage[], evidence: EvidenceItem[]): PickerImage[] {
  const ownItems = own.map((im, i) => ({
    key: `puzzle-${im.id}`, label: `Puzzle image ${i + 1}`, mediaId: im.media_id, url: im.media_url,
  }));
  const evItems = evidence
    .flatMap((e) => (e.media_id != null && e.media_url != null
      ? [{ id: e.id, mediaId: e.media_id, url: e.media_url }] : []))
    .map((e, i) => ({
      key: `evidence-${e.id}`, label: `Evidence image ${i + 1}`, mediaId: e.mediaId, url: e.url,
    }));
  return [...ownItems, ...evItems];
}
