// The equity chart's reference lines, a buy and hold and a backtest's equal-weight basket (equityFills.ts): faint
// and thin so the equity line drawn over them leads, a backtest's read once a month with a mark at each reading, a dot
// on the buy and hold and a ring on the basket, which tell the two apart; with no ring in view the basket is dashed.
import type { EquityPoint } from "./equityPlace";

/** A reference line's colour, and the island's, which fills its rings. */
export type ReferenceLook = { line: string; fill: string };
/** A line's value at each point, and which of the points are its monthly readings. */
export type Reference = { values: readonly (number | null)[]; read: readonly boolean[] };
export const NONE: Reference = { values: [], read: [] };

const LINE = 0.45, MARK = 0.85, DOT = 1.8, RING = 2.3;  // the line's and the marks' strength; px: their radii
const month = (p: EquityPoint) => new Date(p.time * 1000).toISOString().slice(0, 7);

/** A backtest's `values` read at each month's last day (UTC) and at the first and last they have, on straight lines
 *  between the readings elsewhere; a paper run's, a point a minute, kept whole and unmarked. */
export function monthly(points: readonly EquityPoint[], values: readonly (number | null)[]): Reference {
  const out = [...values], read = points.map(() => false);
  let from = -1;
  points.forEach((p, i) => {
    const v = values[i], next = points[i + 1];
    if (v == null || !p.day) { from = -1; return; }
    if (from >= 0 && next?.day && values[i + 1] != null && month(next) === month(p)) return;
    for (let k = from + 1; from >= 0 && k < i; k++) out[k] = values[from]! + ((v - values[from]!) * (k - from)) / (i - from);
    read[i] = true;
    from = i;
  });
  return { values: out, read };
}

/** The line through `at` (device px, `hr` a px) and its marks at `marks`: rings, or dots. */
export function drawReference(c: CanvasRenderingContext2D, hr: number, at: readonly (readonly [number, number])[], marks: readonly (readonly [number, number])[], look: ReferenceLook, rings: boolean): void {
  if (at.length < 2) return;
  const line = new Path2D(), spots = new Path2D(), r = (rings ? RING : DOT) * hr;
  at.forEach(([x, y], k) => line[k ? "lineTo" : "moveTo"](x, y));
  for (const [x, y] of marks) { spots.moveTo(x + r, y); spots.arc(x, y, r, 0, 2 * Math.PI); }
  c.save();
  Object.assign(c, { lineJoin: "round", strokeStyle: look.line, lineWidth: Math.max(1, Math.round(hr)), globalAlpha: LINE });
  if (rings && !marks.some(([x]) => x >= 0 && x <= c.canvas.width)) c.setLineDash([4 * hr, 4 * hr]);
  c.stroke(line);
  c.setLineDash([]);
  if (rings) Object.assign(c, { globalAlpha: 1, fillStyle: look.fill });
  else Object.assign(c, { globalAlpha: MARK, fillStyle: look.line });
  c.fill(spots);
  if (rings) { c.globalAlpha = MARK; c.stroke(spots); }
  c.restore();
}
