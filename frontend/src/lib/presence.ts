import type { ActivityEvent } from "../types";

/** Live "people on this puzzle" counts from `presence` websocket events, keyed
 *  by the puzzle's TEXT channel id (the event's channel_id). */
export type LivePresence = Record<string, number>;

export const emptyPresence: LivePresence = {};

export function applyPresenceEvent(state: LivePresence, ev: ActivityEvent): LivePresence {
  // A (re)connect or a dropped-events notice means live values may be stale:
  // forget them so the board payload is authoritative again.
  if (ev.type === "ready" || ev.type === "resync") return emptyPresence;
  if (ev.type !== "presence" || !ev.channel_id || typeof ev.presence_count !== "number") return state;
  if (state[ev.channel_id] === ev.presence_count) return state;
  return { ...state, [ev.channel_id]: ev.presence_count };
}

/** A live event overrides the payload's count once one has arrived. */
export function puzzlePresenceCount(
  p: { channel_id: string | null; presence_count: number },
  live: LivePresence,
): number {
  const hit = p.channel_id ? live[p.channel_id] : undefined;
  return hit ?? p.presence_count ?? 0;
}
