import { STAMP_GEOMETRY, resolvePaint, type Primitive, type StampSymbol } from "../lib/stamps";

/** One stamp symbol as inline SVG, from the same data the snapshot draws. */
export function StampGlyph({ symbol, colour, opacity = 1, size }: {
  symbol: StampSymbol; colour: string; opacity?: number; size: number;
}) {
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} opacity={opacity}
         style={{ display: "block", overflow: "visible" }} aria-hidden>
      {STAMP_GEOMETRY[symbol].map((p, i) => <Prim key={i} p={p} colour={colour} />)}
    </svg>
  );
}

function Prim({ p, colour }: { p: Primitive; colour: string }) {
  const common = {
    fill: resolvePaint(p.fill, colour) ?? "none",
    stroke: resolvePaint(p.stroke, colour),
    strokeWidth: p.stroke ? p.width : undefined,
    strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
  };
  if (p.t === "circle") return <circle cx={p.cx} cy={p.cy} r={p.r} {...common} />;
  if (p.t === "rect") return <rect x={p.x} y={p.y} width={p.w} height={p.h} {...common} />;
  const pts = p.points.map(([x, y]) => `${x},${y}`).join(" ");
  return p.closed ? <polygon points={pts} {...common} /> : <polyline points={pts} {...common} />;
}
