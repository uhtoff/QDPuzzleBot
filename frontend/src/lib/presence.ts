import type { ActivityEvent } from "../types";

/** Live "people on this puzzle" counts from `presence` websocket events, keyed
 *  by the puzzle's TEXT channel id (the event's channel_id). */
export type LivePresence = Record<string, number>;

export const emptyPresence: LivePresence = {};

export function applyPresenceEvent(state: LivePresence, ev: ActivityEvent): LivePresence {
  if (ev.type !== "presence" || !ev.channel_id || typeof ev.presence_count !== "number") return state;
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
