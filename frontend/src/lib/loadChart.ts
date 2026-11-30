export type LoadPoint = [number, number | null];
export interface LoadSeries {
  label: string;
  points: LoadPoint[];
}
export interface LoadPanel {
  key: string;
  title: string;
  unit: string;
  limit: number | null;
  series: LoadSeries[];
}
export interface LoadServer {
  guild_id: string;
  name: string;
  hunts: { uid: string; name: string }[];
  categories: number;
  channels: number;
  roles: number;
  peak_google_per_min: number | null;
  peak_db_qps: number | null;
}

/** Top of the y axis: the larger of the data max and the limit, plus 10% headroom. */
export function yMaxFor(series: LoadSeries[], limit: number | null): number {
  let m = limit ?? 0;
  for (const s of series)
    for (const [, v] of s.points) if (v !== null && v > m) m = v;
  return m > 0 ? m * 1.1 : 1;
}

/** SVG path for one series over its own time extent; null values break the line. */
export function toPath(
  points: LoadPoint[],
  width: number,
  height: number,
  yMax: number,
  tMin?: number,
  tMax?: number,
): string {
  if (points.length === 0) return "";
  const lo = tMin ?? points[0][0];
  const hi = tMax ?? points[points.length - 1][0];
  const span = hi - lo || 1;
  let d = "";
  let pen = false;
  for (const [t, v] of points) {
    if (v === null) {
      pen = false;
      continue;
    }
    const x = ((t - lo) / span) * width;
    const y = height - (v / yMax) * height;
    d += `${pen ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
    pen = true;
  }
  return d;
}

/** *count* evenly spaced times from *tMin* to *tMax* inclusive (ascending). */
export function timeTicks(tMin: number, tMax: number, count: number): number[] {
  if (count < 2 || tMax <= tMin) return [tMin];
  return Array.from({ length: count }, (_, i) => tMin + ((tMax - tMin) * i) / (count - 1));
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Local-time axis label: HH:MM for spans up to 24h, otherwise "D Mon". *t* is epoch seconds. */
export function formatTick(t: number, spanSeconds: number): string {
  const d = new Date(t * 1000);
  if (spanSeconds <= 86400) {
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  return `${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

/** A y-axis / limit value: bytes get a unit; others 2 sig. decimals under 10, 1 up to 100, none above. */
export function formatValue(v: number, unit: string): string {
  const trim = (n: number) => n.toFixed(1).replace(/\.0$/, "");
  if (unit === "bytes") {
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i++;
    }
    return `${v >= 100 || i === 0 ? v.toFixed(0) : trim(v)} ${units[i]}`;
  }
  return v >= 100 ? v.toFixed(0) : v >= 10 ? trim(v) : v.toFixed(2).replace(/\.?0+$/, "") || "0";
}
