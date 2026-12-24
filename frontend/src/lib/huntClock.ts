// What the hunt's one-line clock says: the next thing that happens to the hunt
// (it starts, it ends) and how far off that is.

export type HuntClock =
  | { kind: "starts" | "ends"; at: number; remainingMs: number }
  | { kind: "ended"; at: number }
  | { kind: "open" };

/** `start` and `end` are Unix seconds, as the API sends them; a start of 0 or null is "not set". */
export function huntClock(start: number | null, end: number | null, nowMs: number): HuntClock {
  if (start != null && start > 0 && nowMs < start * 1000) {
    return { kind: "starts", at: start, remainingMs: start * 1000 - nowMs };
  }
  if (end == null) return { kind: "open" };
  if (nowMs < end * 1000) return { kind: "ends", at: end, remainingMs: end * 1000 - nowMs };
  return { kind: "ended", at: end };
}

/** "1d 18h", "3h 20m", "12m": the two largest units, rounded down. */
export function formatRemaining(ms: number): string {
  const mins = Math.floor(ms / 60000);
  if (mins < 1) return "under a minute";
  const days = Math.floor(mins / 1440);
  const hours = Math.floor((mins % 1440) / 60);
  const m = mins % 60;
  if (days > 0) return hours > 0 ? `${days}d ${hours}h` : `${days}d`;
  if (hours > 0) return m > 0 ? `${hours}h ${m}m` : `${hours}h`;
  return `${m}m`;
}
