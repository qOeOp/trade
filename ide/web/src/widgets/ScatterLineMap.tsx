import { scaleLinear } from "@visx/scale";
import { pct } from "../lib/format";
import type { HistoryLine, HistoryRow } from "../lib/historyApi";
import { tint, v } from "../theme/roles";

const W = 360, H = 168, M = { top: 8, right: 12, bottom: 20, left: 40 }, R = 4;
const font = { fontSize: 11, fill: v("fg-muted"), className: "tabular-nums" };
const whole = (n: number) => `${Math.round(n * 100)}%`;

/** Where a participant stands: its holdout once read (filled), else its veto years' median return and worst drawdown
 *  (hollow); null without either. */
function place(row: HistoryRow): { x: number; y: number; holdout: boolean } | null {
  const s = row.summary;
  if (!s) return null;
  if (s.holdout.annual_return != null && s.holdout.mark_max_drawdown != null) return { x: s.holdout.mark_max_drawdown, y: s.holdout.annual_return, holdout: true };
  if (s.veto.median_annual_return != null && s.veto.worst_mark_max_drawdown != null) return { x: s.veto.worst_mark_max_drawdown, y: s.veto.median_annual_return, holdout: false };
  return null;
}

/** A line's participants by annual return against max drawdown, the corner meeting both targets shaded, so how far the
 *  line is from its targets reads at a glance before the table; the closest participant is marked. */
export function LineMap({ line, closest }: { line: HistoryLine; closest: number | null }) {
  const t = line.targets, points = line.rows.flatMap((r) => { const p = place(r); return p ? [{ ...p, row: r }] : []; });
  if (!t || t.max_drawdown == null || t.annual_return == null || !points.length) return null;
  const w = W - M.left - M.right, h = H - M.top - M.bottom;
  const xMax = Math.max(t.max_drawdown * 1.5, ...points.map((p) => p.x)) * 1.05;
  const ys = [t.annual_return * 1.5, 0, ...points.map((p) => p.y)];
  const x = scaleLinear<number>({ domain: [0, xMax], range: [0, w], nice: true });
  const y = scaleLinear<number>({ domain: [Math.min(...ys), Math.max(...ys)], range: [h, 0], nice: true });
  const x1 = (x.domain() as [number, number])[1], [y0, y1] = y.domain() as [number, number];
  return (
    <svg width={W} height={H} className="shrink-0" role="img" aria-label={`${line.line}: participants by return and drawdown`}>
      <g transform={`translate(${M.left},${M.top})`}>
        <rect x={0} y={y(y1)} width={x(t.max_drawdown)} height={y(t.annual_return) - y(y1)} fill={tint("meets", 22)} />
        <line x1={0} x2={w} y1={y(0)} y2={y(0)} stroke={v("line")} />
        <line x1={x(t.max_drawdown)} x2={x(t.max_drawdown)} y1={0} y2={h} stroke={v("meets")} strokeDasharray="2 3" opacity={0.6} />
        <line x1={0} x2={w} y1={y(t.annual_return)} y2={y(t.annual_return)} stroke={v("meets")} strokeDasharray="2 3" opacity={0.6} />
        {points.map((p) => {
          const near = p.row.run === closest, fill = p.holdout ? v(near ? "selected-mark" : "fg-muted") : v("island");
          return (
            <circle key={p.row.run} cx={x(p.x)} cy={y(p.y)} r={near ? R + 1 : R} fill={fill} stroke={p.holdout && !near ? v("island") : v(near ? "selected-mark" : "fg-muted")} strokeWidth={1.25}>
              <title>{`${p.row.candidate ?? p.row.source_sha256.slice(0, 12)} · ${p.holdout ? "holdout" : "veto years"}: return ${pct(p.y)}, drawdown ${pct(p.x)}`}</title>
            </circle>
          );
        })}
        <text x={-6} y={y(y1) + 4} textAnchor="end" {...font}>{whole(y1)}</text>
        <text x={-6} y={y(t.annual_return) + 3} textAnchor="end" {...font}>{whole(t.annual_return)}</text>
        <text x={-6} y={y(y0)} textAnchor="end" {...font}>{whole(y0)}</text>
        <text x={0} y={h + 14} {...font}>DD 0</text>
        <text x={x(t.max_drawdown)} y={h + 14} textAnchor="middle" {...font}>{whole(t.max_drawdown)}</text>
        <text x={x(x1)} y={h + 14} textAnchor="end" {...font}>{whole(x1)}</text>
      </g>
    </svg>
  );
}
