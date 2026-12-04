/** Optimistic edits to an image's cached mark list.
 *
 *  The editor puts a mark on screen the moment it is drawn and saves it in the
 *  background. Most solvers are an ocean away from the server, so waiting for
 *  the save (and then a refetch) made every stroke vanish for a few hundred ms
 *  before reappearing. These are the pure list edits the mutation hooks in
 *  api.ts apply to the cache; the server's answer then replaces the guess.
 */
import type { MarkKind, MarkStyle, MediaMark } from "../types";

/** The geometry half of a write. Style travels separately because it is the
 *  only part an existing mark can change. */
export type MarkPayload = {
  kind: MarkKind;
  points: [number, number][];
  text?: string;
  size?: number;
  symbol?: string;
};

/** What a PATCH may change about a mark. */
export type MarkPatch = {
  style?: Partial<MarkStyle>;
  text?: string;
  points?: [number, number][];
};

let lastPendingId = 0;

/** A fresh id for a mark not yet saved. Negative, so it can never collide
 *  with a real (AUTO_INCREMENT) id. */
export function nextPendingId(): number {
  lastPendingId -= 1;
  return lastPendingId;
}

/** True for a mark still being saved. It is on screen but has no server id
 *  yet, so it cannot be erased, moved or edited until the save lands. */
export function isPendingMark(m: Pick<MediaMark, "id">): boolean {
  return m.id < 0;
}

/** The style the server stores for `style`: parse_style's defaults, and the
 *  colour lower-cased. Mirrors bot/core/markup_shape.py parse_style. */
function fullStyle(style: Partial<MarkStyle>, base?: MarkStyle): MarkStyle {
  return {
    colour: (style.colour ?? base?.colour ?? "#000000").toLowerCase(),
    width: style.width ?? base?.width ?? 0.004,
    opacity: style.opacity ?? base?.opacity ?? 1,
    arrow: style.arrow ?? base?.arrow ?? false,
  };
}

/** A mark as the server will store it, for drawing before the save returns.
 *  Mirrors bot/core/markup_shape.py parse_mark. */
export function pendingMark(
  mediaId: number, id: number, mark: MarkPayload, style: Partial<MarkStyle>,
): MediaMark {
  const shape: MediaMark["shape"] = { points: mark.points };
  if (mark.kind === "text" || mark.kind === "stamp") shape.size = mark.size;
  if (mark.kind === "stamp") shape.symbol = mark.symbol;
  return {
    id, media_id: mediaId, kind: mark.kind, shape,
    style: fullStyle(style),
    text: mark.kind === "text" ? (mark.text ?? "").trim() : null,
  };
}

export function withMark(list: MediaMark[] | undefined, mark: MediaMark): MediaMark[] {
  return [...(list ?? []), mark];
}

/** Swap the saved mark in for its pending stand-in, in the same place so it
 *  keeps its stacking order. A pending mark already gone (a refetch landed
 *  first) is not re-added: the refetch is the newer truth. */
export function replaceMark(list: MediaMark[] | undefined, pendingId: number, saved: MediaMark): MediaMark[] {
  return (list ?? []).map((m) => (m.id === pendingId ? saved : m));
}

export function withoutMark(list: MediaMark[] | undefined, id: number): MediaMark[] {
  return (list ?? []).filter((m) => m.id !== id);
}

export function patchMark(list: MediaMark[] | undefined, id: number, patch: MarkPatch): MediaMark[] {
  return (list ?? []).map((m) => {
    if (m.id !== id) return m;
    return {
      ...m,
      shape: patch.points ? { ...m.shape, points: patch.points } : m.shape,
      style: patch.style ? fullStyle(patch.style, m.style) : m.style,
      text: patch.text !== undefined ? patch.text.trim() : m.text,
    };
  });
}
