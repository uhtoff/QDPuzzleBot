// A date and time as the dashboard shows one: the reader's own locale and time zone, to
// the minute. Nothing on the dashboard is read to the second.
export function shortDateTime(at: Date | number | string): string {
  return new Date(at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
}
