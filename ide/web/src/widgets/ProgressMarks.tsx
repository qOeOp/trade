// The small marks of progress toward the targets the History page draws in its rows: a target meter, a line of a
// participant's return over its segments with the target dashed, and a line's replayed segments as a bar. Each is
// drawn at whole pixels so its edges stay crisp at any device pixel ratio.
import { useId } from "react";
import { meter, pctTo } from "../model/historyLine";

/** A target meter on one line: the reading right-aligned in tabular figures, then a 4px track with rounded ends whose
 *  middle is the target, a 1px hairline 8px tall, filled in the meets colour when the target holds and in the misses
 *  colour when it is short. A return must pass the middle; a drawdown must stop short of it. */
export function TargetMeter({ value, target, kind, track = 32 }: { value: number; target: number | null | undefined; kind: "return" | "DD"; track?: number }) {
  if (target == null) return <span className="w-10 shrink-0 text-right">{pctTo(value, 1)}</span>;
  const { fill, ok } = meter(value, target, kind), w = fill > 0 ? Math.max(4, Math.round(fill * track)) : 0, mid = Math.floor(track / 2);
  return (
    <span className="flex h-5 shrink-0 items-center gap-1">
      <span className={`w-10 shrink-0 text-right tabular-nums ${ok ? "text-fg" : "text-misses-fg"}`}>{pctTo(value, 1)}</span>
      <svg width={track} height={8} viewBox={`0 0 ${track} 8`} aria-hidden className="block shrink-0">
        <rect x={0} y={2} width={track} height={4} rx={2} className="fill-grid" />
        {w > 0 && <rect x={0} y={2} width={w} height={4} rx={2} className={ok ? "fill-meets" : "fill-misses"} />}
        <rect x={mid} y={0} width={1} height={8} className="fill-fg-muted" shapeRendering="crispEdges" />
      </svg>
    </span>
  );
}

/** A monotone cubic (Fritsch–Carlson) through the points, as an SVG path: it never overshoots between two readings. */
function monotone(xs: readonly number[], ys: readonly number[]): string {
  const n = xs.length, d = xs.slice(1).map((x, i) => (ys[i + 1]! - ys[i]!) / (x - xs[i]!));
  const m = xs.map((_, i) => (i === 0 ? d[0]! : i === n - 1 ? d[n - 2]! : d[i - 1]! * d[i]! <= 0 ? 0 : (d[i - 1]! + d[i]!) / 2));
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
    const a = m[i]! / d[i]!, b = m[i + 1]! / d[i]!, h = Math.hypot(a, b);
    if (h > 3) { m[i] = (3 * a / h) * d[i]!; m[i + 1] = (3 * b / h) * d[i]!; }
  }
  const f = (v: number) => v.toFixed(2);
  let path = `M${f(xs[0]!)},${f(ys[0]!)}`;
  for (let i = 0; i < n - 1; i++) {
    const dx = (xs[i + 1]! - xs[i]!) / 3;
    path += ` C${f(xs[i]! + dx)},${f(ys[i]! + m[i]! * dx)} ${f(xs[i + 1]! - dx)},${f(ys[i + 1]! - m[i + 1]! * dx)} ${f(xs[i + 1]!)},${f(ys[i + 1]!)}`;
  }
  return path;
}

/** A participant's annual return over its segments, one x position per segment slot, oldest first: a thin curve with
 *  a point at each reading, broken where a slot has no reading (null), over a dot-matrix fill clipped to the area under
 *  it (1px dots on a 3px pitch), the return target as a faint dashed line, the last reading a larger dot in the text
 *  colour. Padded so nothing clips; no glow, which blurs at this height. */
export function SegmentLine({ values, target, width = 160, height = 24 }: { values: readonly (number | null)[]; target: number | null | undefined; width?: number; height?: number }) {
  const id = useId(), read = values.filter((v): v is number => v != null);
  if (read.length < 2) return <span className="text-fg-ghost">–</span>;
  const pad = 3, lo = Math.min(...read, target ?? Infinity), hi = Math.max(...read, target ?? -Infinity), span = hi - lo || 1;
  const x = (i: number) => pad + (i * (width - 2 * pad)) / Math.max(1, values.length - 1), y = (v: number) => pad + ((hi - v) / span) * (height - 2 * pad);
  // The runs of consecutive readings, each its own piece of curve.
  const runs: { xs: number[]; ys: number[] }[] = [];
  values.forEach((v, i) => {
    if (v == null) return;
    const last = runs[runs.length - 1];
    if (last && values[i - 1] != null) { last.xs.push(x(i)); last.ys.push(y(v)); } else runs.push({ xs: [x(i)], ys: [y(v)] });
  });
  const end = values.reduce<number>((k, v, i) => (v == null ? k : i), 0), ty = target == null ? null : Math.round(y(target)) + 0.5;
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden className="block shrink-0 overflow-visible">
      <defs>
        <pattern id={`${id}d`} width={3} height={3} patternUnits="userSpaceOnUse"><rect width={1} height={1} className="fill-fg-muted" /></pattern>
        {runs.map((r, k) => r.xs.length > 1 && <clipPath key={k} id={`${id}c${k}`}>
          <path d={`${monotone(r.xs, r.ys)} L${r.xs[r.xs.length - 1]!.toFixed(2)},${height} L${r.xs[0]!.toFixed(2)},${height} Z`} /></clipPath>)}
      </defs>
      {runs.map((r, k) => r.xs.length > 1 && <rect key={k} x={r.xs[0]} y={0} width={r.xs[r.xs.length - 1]! - r.xs[0]!} height={height}
                                                    fill={`url(#${id}d)`} opacity={0.45} clipPath={`url(#${id}c${k})`} />)}
      {ty != null && <line x1={0} x2={width} y1={ty} y2={ty} className="stroke-meets" strokeWidth={1} strokeDasharray="2 3" opacity={0.45} shapeRendering="crispEdges" />}
      {runs.map((r, k) => r.xs.length > 1 && <path key={k} d={monotone(r.xs, r.ys)} fill="none" className="stroke-fg-muted" strokeWidth={1.25} strokeLinejoin="round" strokeLinecap="round" />)}
      {values.map((v, i) => v != null && i !== end && <circle key={i} cx={x(i)} cy={y(v)} r={1.5} className="fill-fg-muted stroke-island" strokeWidth={1} />)}
      <circle cx={x(end)} cy={y(values[end]!)} r={2} className="fill-fg stroke-island" strokeWidth={1} />
    </svg>
  );
}

/** A line's planned segments as one 4px bar with rounded ends: those replayed and valid, a 1px gap, those invalid, then
 *  the rest not run yet. */
export function ReplayBar({ valid, invalid, total, width = 64 }: { valid: number; invalid: number; total: number; width?: number }) {
  const part = (n: number) => ({ flex: `0 0 ${(n / Math.max(1, total)) * width}px` });
  return (
    <span className="flex h-1 shrink-0 gap-px overflow-hidden rounded-full" style={{ width }} aria-hidden>
      {valid > 0 && <span className="bg-fg-muted" style={part(valid)} />}
      {invalid > 0 && <span className="bg-fail" style={part(invalid)} />}
      <span className="flex-1 bg-grid" />
    </span>
  );
}
