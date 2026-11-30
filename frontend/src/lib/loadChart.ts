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
