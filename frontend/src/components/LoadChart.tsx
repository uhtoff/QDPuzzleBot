import { Paper, Text } from "@mantine/core";
import { toPath, yMaxFor, type LoadPanel } from "../lib/loadChart";

const W = 600;
const H = 160;
const PAD = { l: 44, r: 8, t: 8, b: 18 };
const COLORS = [
  "var(--mantine-color-blue-5)",
  "var(--mantine-color-orange-6)",
  "var(--mantine-color-teal-6)",
  "var(--mantine-color-grape-5)",
  "var(--mantine-color-yellow-6)",
  "var(--mantine-color-red-6)",
];

function fmt(v: number, unit: string): string {
  if (unit === "bytes") {
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i++;
    }
    return `${v >= 100 || i === 0 ? v.toFixed(0) : v.toFixed(1)} ${units[i]}`;
  }
  return v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2).replace(/\.?0+$/, "") || "0";
}

export function LoadChart({ panel }: { panel: LoadPanel }) {
  const { series, limit, unit } = panel;
  const yMax = yMaxFor(series, limit);
  const iw = W - PAD.l - PAD.r;
  const ih = H - PAD.t - PAD.b;
  const times = series.flatMap((s) => s.points.map((p) => p[0]));
  const tMin = times.length ? Math.min(...times) : 0;
  const tMax = times.length ? Math.max(...times) : 1;
  const hasData = series.some((s) => s.points.some((p) => p[1] !== null));
  const limitY = limit !== null ? ih - (limit / yMax) * ih : 0;
  const stroke = "var(--mantine-color-default-border)";
  return (
    <Paper withBorder p="sm" radius="md">
      <Text fw={600} size="sm">
        {panel.title}{" "}
        <Text span c="dimmed" size="xs">
          ({unit})
        </Text>
      </Text>
      {hasData ? (
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width="100%"
          role="img"
          aria-label={`${panel.title} (${unit})`}
          style={{ display: "block" }}
        >
          <g transform={`translate(${PAD.l} ${PAD.t})`}>
            <line x1={0} x2={iw} y1={ih} y2={ih} stroke={stroke} />
            <line x1={0} x2={0} y1={0} y2={ih} stroke={stroke} />
            <text x={-4} y={4} textAnchor="end" fontSize={10} fill="var(--mantine-color-dimmed)">
              {fmt(yMax, unit)}
            </text>
            <text x={-4} y={ih} textAnchor="end" fontSize={10} fill="var(--mantine-color-dimmed)">
              0
            </text>
            {limit !== null && (
              <>
                <line
                  x1={0}
                  x2={iw}
                  y1={limitY}
                  y2={limitY}
                  stroke="var(--mantine-color-red-6)"
                  strokeDasharray="4 3"
                  strokeWidth={1}
                />
                <text
                  x={iw}
                  y={Math.max(limitY - 3, 9)}
                  textAnchor="end"
                  fontSize={10}
                  fill="var(--mantine-color-red-6)"
                >
                  limit {fmt(limit, unit)}
                </text>
              </>
            )}
            {series.map((s, i) => (
              <path
                key={s.label}
                d={toPath(s.points, iw, ih, yMax, tMin, tMax)}
                fill="none"
                stroke={COLORS[i % COLORS.length]}
                strokeWidth={1.5}
              />
            ))}
          </g>
        </svg>
      ) : (
        <Text size="sm" c="dimmed" py="md">
          No data in this range.
        </Text>
      )}
      <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 12px" }}>
        {series.map((s, i) => (
          <Text key={s.label} size="xs" c="dimmed">
            <span
              style={{
                display: "inline-block",
                width: 10,
                height: 3,
                marginRight: 4,
                verticalAlign: "middle",
                background: COLORS[i % COLORS.length],
              }}
            />
            {s.label}
          </Text>
        ))}
      </div>
    </Paper>
  );
}
