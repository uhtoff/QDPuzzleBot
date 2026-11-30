import { useEffect, useRef, useState, type RefObject } from "react";
import { Paper, Text } from "@mantine/core";
import { formatTick, formatValue, timeTicks, toPath, yMaxFor, type LoadPanel } from "../lib/loadChart";

const DEFAULT_W = 600;
const H = 160;
// 1 SVG unit = 1 CSS px (the viewBox width is the measured container width),
// so text is FONT px at every screen width.
const FONT = 11;
const PAD = { l: 56, r: 12, t: 16, b: 22 };
const TICKS = 4;
const COLORS = [
  "var(--mantine-color-blue-5)",
  "var(--mantine-color-orange-6)",
  "var(--mantine-color-teal-6)",
  "var(--mantine-color-grape-5)",
  "var(--mantine-color-yellow-6)",
  "var(--mantine-color-red-6)",
];

function useWidth(): [RefObject<HTMLDivElement>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(DEFAULT_W);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(Math.round(el.getBoundingClientRect().width) || DEFAULT_W);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width) || DEFAULT_W));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export function LoadChart({ panel }: { panel: LoadPanel }) {
  const [wrapRef, W] = useWidth();
  const { series, limit, unit } = panel;
  const yMax = yMaxFor(series, limit);
  const iw = W - PAD.l - PAD.r;
  const ih = H - PAD.t - PAD.b;
  const times = series.flatMap((s) => s.points.map((p) => p[0]));
  const tMin = times.length ? Math.min(...times) : 0;
  const tMax = times.length ? Math.max(...times) : 1;
  const hasData = series.some((s) => s.points.some((p) => p[1] !== null));
  const limitY = limit !== null ? ih - (limit / yMax) * ih : 0;
  const ticks = timeTicks(tMin, tMax, TICKS);
  const stroke = "var(--mantine-color-default-border)";
  return (
    <Paper withBorder p="sm" radius="md">
      <Text fw={600} size="sm">
        {panel.title}{" "}
        <Text span c="dimmed" size="xs">
          ({unit})
        </Text>
      </Text>
      <div ref={wrapRef}>
      {hasData ? (
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width={W}
          height={H}
          role="img"
          aria-label={`${panel.title} (${unit})`}
          style={{ display: "block" }}
        >
          <g transform={`translate(${PAD.l} ${PAD.t})`}>
            <line x1={0} x2={iw} y1={ih} y2={ih} stroke={stroke} />
            <line x1={0} x2={0} y1={0} y2={ih} stroke={stroke} />
            <text x={-4} y={FONT * 0.35} textAnchor="end" fontSize={FONT} fill="var(--mantine-color-dimmed)">
              {formatValue(yMax, unit)}
            </text>
            <text x={-4} y={ih} textAnchor="end" fontSize={FONT} fill="var(--mantine-color-dimmed)">
              0
            </text>
            {ticks.map((t, i) => (
              <text
                key={t}
                x={((t - tMin) / (tMax - tMin || 1)) * iw}
                y={ih + FONT + 4}
                textAnchor={i === 0 ? "start" : i === ticks.length - 1 && ticks.length > 1 ? "end" : "middle"}
                fontSize={FONT}
                fill="var(--mantine-color-dimmed)"
              >
                {formatTick(t, tMax - tMin)}
              </text>
            ))}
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
                  y={limitY - 4}
                  textAnchor="end"
                  fontSize={FONT}
                  fill="var(--mantine-color-red-6)"
                >
                  limit {formatValue(limit, unit)}
                </text>
              </>
            )}
            {series.map((s, i) => (
              <path
                key={`${i}:${s.label}`}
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
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 12px" }}>
        {series.map((s, i) => (
          <Text key={`${i}:${s.label}`} size="xs" c="dimmed">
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
