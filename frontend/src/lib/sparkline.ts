// Pure helpers for the puzzle-list activity sparkline (ActivitySparkline.tsx).

/** Bar height 0–1 from the bar's busiest 5 minutes of chat, against the hunt's
 * scale (fullChat: chat in 5 minutes that fills the bar), so puzzles in one hunt
 * compare. Square-rooted so a message or two is still visible. */
export function barHeight(peak: number, fullChat: number): number {
  if (peak <= 0) return 0;
  if (fullChat <= 0) return 1;
  return Math.min(1, Math.sqrt(peak / fullChat));
}

/** The latest of several ISO timestamps, ignoring missing ones. */
export function latestActivity(
  ...stamps: (string | null | undefined)[]
): string | null {
  let best: string | null = null;
  let bestMs = -Infinity;
  for (const s of stamps) {
    if (!s) continue;
    const ms = Date.parse(s);
    if (ms > bestMs) {
      best = s;
      bestMs = ms;
    }
  }
  return best;
}
