/** What a puzzle's image strip shows, and how a deep link resolves against it. */
import type { EvidenceItem, PuzzleImage } from "../types";

export type StripItem =
  | { kind: "own"; image: PuzzleImage }
  | { kind: "evidence"; item: EvidenceItem };

/** The one thing an evidence row's source shows: a puzzle, a hunt sheet, a
 *  canvas region, or nothing. The three sources are mutually exclusive
 *  server-side. */
export function evidenceSourceLabel(item: EvidenceItem): string {
  return item.source_puzzle_name ?? item.source_sheet_name ?? item.source_region_name ?? "—";
}

/** Own images by position, then evidence that came FROM this puzzle or is
 *  attached TO it and has an image, oldest first. Each item appears once. */
export function stripItems(
  own: PuzzleImage[],
  evidence: EvidenceItem[],
  puzzleId: number,
): StripItem[] {
  const ownItems: StripItem[] = [...own]
    .sort((a, b) => a.position - b.position)
    .map((image) => ({ kind: "own", image }));
  const evItems: StripItem[] = evidence
    .filter((e) => (e.source_puzzle_id === puzzleId || e.target_puzzle_id === puzzleId) && e.media_id != null)
    .sort((a, b) => (a.created_at ?? "").localeCompare(b.created_at ?? ""))
    .map((item) => ({ kind: "evidence", item }));
  return [...ownItems, ...evItems];
}

export const IMAGE_GONE_NOTICE = "That image is no longer on the dashboard";

/** An image-only link (sourceless evidence, a mini's evidence or own image)
 *  is still good while some evidence item in the hunt carries that image, or
 *  a mini puzzle holds it as one of its own (`miniImageIds`). */
export function imageOnlyLinkLive(
  mediaId: number, evidence: EvidenceItem[], miniImageIds: number[] = [],
): boolean {
  return evidence.some((e) => e.media_id === mediaId) || miniImageIds.includes(mediaId);
}

export const ARCHIVED_NOTICE = "This hunt is archived \u2014 the image can't be marked up";

export function stripItemMediaId(item: StripItem): number | null {
  return item.kind === "own" ? item.image.media_id : item.item.media_id;
}

export function resolveDeepLink(
  link: { puzzleId: number | null; mediaId: number | null },
  puzzles: { id: number }[],
  items: StripItem[],
): { puzzleId: number | null; mediaId: number | null; notice: string | null } {
  if (link.puzzleId == null || !puzzles.some((p) => p.id === link.puzzleId)) {
    // The image may still exist on its own, so keep it to open image-only.
    return { puzzleId: null, mediaId: link.mediaId, notice: "That puzzle no longer exists" };
  }
  if (link.mediaId == null) {
    return { puzzleId: link.puzzleId, mediaId: null, notice: null };
  }
  if (items.some((i) => stripItemMediaId(i) === link.mediaId)) {
    return { puzzleId: link.puzzleId, mediaId: link.mediaId, notice: null };
  }
  return {
    puzzleId: link.puzzleId,
    mediaId: null,
    notice: "That image is no longer on this puzzle",
  };
}
