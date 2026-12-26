// A date and time as the dashboard shows one: the reader's own locale and time zone, to
// the minute. Nothing on the dashboard is read to the second.
export function shortDateTime(at: Date | number | string): string {
  return new Date(at).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
}

/** A day and time with no year, for something near enough not to need one: "Sat 5 Dec, 18:00". */
export function shortDayTime(at: Date | number | string): string {
  return new Date(at).toLocaleString(undefined, {
    weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

/** The month a thing happened in, for something long past: "December 2026". */
export function monthYear(at: Date | number | string): string {
  return new Date(at).toLocaleString(undefined, { month: "long", year: "numeric" });
}
