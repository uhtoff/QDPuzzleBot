// What the hunt's one-line clock says: the next thing that happens to the hunt
// (it starts, it ends) and how far off that is.
import { monthYear, shortDayTime } from "./when";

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

/** What a hunt list card says about when: a running hunt's next moment, as on its board
 *  ("Ends Sat 5 Dec, 18:00 (in 1d 18h)"), or the month an old hunt was held. Null for a
 *  running hunt with nothing coming (no end set), and for an old one with no date at all. */
export function huntCardWhen(
  hunt: { archived: boolean; start_timestamp: number | null; end_timestamp: number | null; start_time: string | null },
  nowMs: number,
): string | null {
  if (hunt.archived) {
    // The start set on the hunt; failing that, when its row was made.
    const held = hunt.start_timestamp ? hunt.start_timestamp * 1000 : hunt.start_time;
    return held ? monthYear(held) : null;
  }
  const clock = huntClock(hunt.start_timestamp, hunt.end_timestamp, nowMs);
  if (clock.kind === "open") return null;
  if (clock.kind === "ended") return `Ended ${shortDayTime(clock.at * 1000)}`;
  return `${clock.kind === "starts" ? "Starts" : "Ends"} ${shortDayTime(clock.at * 1000)} (in ${formatRemaining(clock.remainingMs)})`;
}
