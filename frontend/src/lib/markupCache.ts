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
  /** Piece marks only. */
  media?: number;
  w?: number;
  ar?: number;
  rot?: number;
  locked?: boolean;
  z?: number;
};

/** What a PATCH may change about a mark. */
export type MarkPatch = {
  style?: Partial<MarkStyle>;
  text?: string;
  points?: [number, number][];
  piece?: { w?: number; rot?: number; locked?: boolean; z?: number };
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
  if (mark.kind === "piece") {
    return {
      id, media_id: mediaId, kind: "piece",
      shape: { points: mark.points, media: mark.media, w: mark.w, ar: mark.ar, rot: mark.rot, locked: mark.locked,
        ...(mark.z != null ? { z: mark.z } : {}) },
      style: {}, text: null,
    };
  }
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
 *  keeps its stacking order. If the saved mark is already there (its live
 *  echo arrived before the POST answered), the stand-in is just dropped. A
 *  stand-in already gone is not re-added. */
export function replaceMark(list: MediaMark[] | undefined, pendingId: number, saved: MediaMark): MediaMark[] {
  const all = list ?? [];
  if (all.some((m) => m.id === saved.id)) return withoutMark(all, pendingId);
  return all.map((m) => (m.id === pendingId ? saved : m));
}

/** True if `incoming` should replace `held`: it is the later change, or there
 *  are no change numbers to tell (a mark not yet saved, or an older server). */
function isNewer(incoming: MediaMark, held: MediaMark): boolean {
  return incoming.seq == null || held.seq == null || incoming.seq > held.seq;
}

/** Put a save's answer in place of the mark it changed, unless the list
 *  already holds a later change to that mark. A mark no longer in the list
 *  (erased meanwhile) is not re-added. */
export function settleMark(list: MediaMark[] | undefined, saved: MediaMark): MediaMark[] {
  return (list ?? []).map((m) => (m.id === saved.id && isNewer(saved, m) ? saved : m));
}

export function withoutMark(list: MediaMark[] | undefined, id: number): MediaMark[] {
  return (list ?? []).filter((m) => m.id !== id);
}

export function patchMark(list: MediaMark[] | undefined, id: number, patch: MarkPatch): MediaMark[] {
  return (list ?? []).map((m) => {
    if (m.id !== id) return m;
    return {
      ...m,
      shape: patch.points || patch.piece
        ? { ...m.shape, ...(patch.points ? { points: patch.points } : {}), ...(patch.piece ?? {}) }
        : m.shape,
      style: patch.style && m.kind !== "piece" ? fullStyle(patch.style, m.style as MarkStyle) : m.style,
      text: patch.text !== undefined ? patch.text.trim() : m.text,
    };
  });
}

/** One change to an image's marks, as a "markup" live event carries it. */
export type MarkupChange =
  | { op: "upsert"; mark: MediaMark; client_token?: string }
  | { op: "delete"; mark_id: number };

/** This page's id, so a tab can recognise the live echo of its own new mark.
 *  Pending ids alone are not enough: every tab counts them from -1. */
export const TAB_ID = Math.random().toString(36).slice(2, 10);

/** The token a new mark's POST carries; the server echoes it in the event. */
export function pendingToken(pendingId: number): string {
  return `${TAB_ID}:${pendingId}`;
}

/** The pending id a token names, if this tab made it. */
function ownPendingId(token: string | undefined): number | null {
  if (!token || !token.startsWith(`${TAB_ID}:`)) return null;
  const id = Number(token.slice(TAB_ID.length + 1));
  return Number.isInteger(id) && id < 0 ? id : null;
}

/** Apply one live change. Idempotent, so a change seen twice (two editors on
 *  the same image, or replayed over a refetch) does no harm. A new mark that
 *  this tab drew replaces its pending stand-in rather than drawing twice. A
 *  change older than the copy already held (by `seq`) leaves that copy alone. */
export function applyMarkupChange(list: MediaMark[] | undefined, change: MarkupChange): MediaMark[] {
  let all = list ?? [];
  if (change.op === "delete") return withoutMark(all, change.mark_id);
  const { mark } = change;
  const pendingId = ownPendingId(change.client_token);
  if (pendingId != null && all.some((m) => m.id === pendingId)) {
    if (!all.some((m) => m.id === mark.id)) return all.map((m) => (m.id === pendingId ? mark : m));
    all = withoutMark(all, pendingId);
  }
  if (all.some((m) => m.id === mark.id)) return settleMark(all, mark);
  return [...all, mark];
}

/** A fetched list made current: this tab's marks still saving are kept on top
 *  (the server has not got them yet), then every change that arrived while the
 *  fetch was in flight is applied again, since the fetch may predate them. */
export function mergeFetched(
  fresh: MediaMark[], current: MediaMark[] | undefined, during: MarkupChange[],
): MediaMark[] {
  let out = [...fresh, ...(current ?? []).filter(isPendingMark)];
  for (const change of during) out = applyMarkupChange(out, change);
  return out;
}
