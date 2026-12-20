// What the equity chart marks on its line besides its layers (equityLayers.ts), as one series primitive: the run's
// deepest drawdowns (DEEPEST, from every minute) each hatched in the loss colour between its peak's level and the
// line down to its trough, its depth beneath the trough (at the line as drawn, whose step may hide the very minute;
// only while the shown stretch fills most of the view), over the closes' arrows (equityCloses.ts). Of a chart of
// several stretches (equityStretches.ts) the drawdowns are the shown stretch's alone. The drawdowns and their depths
// are drawn inside the plot.
import type { IPrimitivePaneView, Logical } from "lightweight-charts";
import { paneView, Primitive, type Scope } from "./primitive";
import type { EquityPoint } from "./equityLayers";
import { perColumn, valueAt, xAt } from "./equityPlace";
import { focused } from "./equityStretches";
import { inPlot, toEdges, type Plot } from "./equityZones";

type NotesLook = { bracket: string; drop: string; dropWash: string; island: string; font: string };
export type Episode = { from: number; to: number; peak: number; trough: number; depth: number };

const DEEPEST = 3, SHALLOW = 0.002;  // the deepest drawdowns marked, none shallower than this
const HATCH = 6;  // px: a drawdown's hatch pitch
const pct = (r: number) => `−${(r * 100).toFixed(2)}%`;

/** The run's drawdowns, peak to trough, deepest first, from its minutes. */
function deepest(minutes: readonly EquityPoint[]): Episode[] {
  const found: Episode[] = [];
  let peak = minutes[0], low = minutes[0];
  const close = () => { if (peak && low && low.value < peak.value) found.push({ from: peak.time, to: low.time, peak: peak.value, trough: low.value, depth: 1 - low.value / peak.value }); };
  for (const p of minutes) if (p.value >= peak!.value) { close(); peak = low = p; } else if (p.value < low!.value) low = p;
  close();
  return found.filter((e) => e.depth >= SHALLOW).sort((a, b) => b.depth - a.depth).slice(0, DEEPEST);
}

export class EquityNotes extends Primitive { private points: readonly EquityPoint[] = [];
  private drops: readonly Episode[] = []; private look: NotesLook | null = null; private shown: number | null = null;

  /** `plot`: where the drawdowns are drawn (equityZones.ts). */
  constructor(private readonly plot: () => Plot) { super(); }

  /** The points drawn and every minute, the colours, the shown stretch (null: every point is its) and its
   *  drawdowns when they are given (a backtest's sealed one), else found from its minutes. */
  set(points: readonly EquityPoint[], minutes: readonly EquityPoint[], look: NotesLook, shown: number | null = null, drops: readonly Episode[] | null = null): void {
    Object.assign(this, { points, look, shown, drops: drops ?? deepest(shown === null ? minutes : minutes.filter((p) => p.stretch === shown)) });
    this.redraw?.();
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [paneView("normal", (s) => inPlot(s.context, this.plot(), s.bitmapSize.width, s.verticalPixelRatio, () => this.under(s))), paneView("top", (s) => this.over(s))];
  }

  private x = (t: number) => (this.chart ? xAt(this.points, this.chart.timeScale(), t) : null);
  private valueAt = (t: number) => valueAt(this.points, t);
  private inView = (x: number) => x >= 0 && x <= (this.chart?.timeScale().width() ?? 0);

  private under({ context: c, horizontalPixelRatio: hr, verticalPixelRatio: vr }: Scope): void {
    const { look, series, chart } = this, range = chart?.timeScale().getVisibleLogicalRange();
    if (!look || !series || !range || this.points.length < 2) return;
    const line = Math.max(1, Math.floor(hr)), Y = (v: number) => Math.round((series.priceToCoordinate(v) ?? Number.NaN) * vr), plot = this.plot();
    c.save();
    for (const e of this.drops) {
      const a = this.x(e.from), b = this.x(e.to);
      if (a === null || b === null || !this.inView(b)) continue;  // a drop whose trough is out of view is not drawn
      const x0 = Math.round(a * hr), x1 = Math.round(b * hr), top = Y(this.valueAt(e.from) ?? e.peak), low = Y(this.valueAt(e.to) ?? e.trough);
      // Between the peak's level and the line down to the trough, hatched: the flat fills beneath it (the
      // gap to the start, the open profit) washed out with the card's colour first, so the hatching reads on any;
      // both fade into the plot's edges (equityZones), where a peak above the plot cuts them.
      const path = new Path2D(), time = chart!.timeScale(), pitch = HATCH * hr, X = (i: number) => (time.logicalToCoordinate(i as Logical) ?? 0) * hr;
      const first = Math.max(0, Math.floor(range.from) - 1), last = Math.min(this.points.length - 1, Math.ceil(range.to) + 1);
      path.moveTo(x0, top);
      for (const i of perColumn(first, last, X, (i) => this.points[i]!.value, (i) => this.points[i]!.time > e.from && this.points[i]!.time < e.to)) path.lineTo(Math.round(X(i)), Y(this.points[i]!.value));
      path.lineTo(x1, low); path.lineTo(x1, top); path.closePath();
      c.save(); c.clip(path);
      c.fillStyle = toEdges(c, plot, vr, look.dropWash); c.fill(path);
      Object.assign(c, { strokeStyle: toEdges(c, plot, vr, look.drop), lineWidth: line });
      c.beginPath();
      for (let x = x0 - (low - top); x < x1; x += pitch) { c.moveTo(x, low); c.lineTo(x + (low - top), top); }
      c.stroke(); c.restore();
    }
    c.restore();
  }

  private over({ context: c, bitmapSize, horizontalPixelRatio: hr, verticalPixelRatio: vr }: Scope): void {
    const { look, series } = this;
    if (!look || !series) return;
    c.save();
    c.font = look.font.replace(/(\d+)px/, (_, n: string) => `${Number(n) * vr}px`);
    c.textBaseline = "middle";
    // Words on a block of the card's colour, so nothing beneath runs through them.
    const label = (text: string, x: number, y: number, colour: string) => {
      const w = c.measureText(text).width;
      x = Math.max(w / 2 + 6 * hr, Math.min(bitmapSize.width - w / 2 - 6 * hr, x));  // kept inside the pane
      const left = x - w / 2, right = left + w + 4 * hr;
      c.fillStyle = look.island;
      c.beginPath(); c.roundRect(Math.round(left - 4 * hr), Math.round(y - 8 * vr), Math.round(right - left + 4 * hr), Math.round(16 * vr), 3 * hr); c.fill();
      c.fillStyle = colour;
      c.fillText(text, Math.round(x), Math.round(y) + 1);
    };
    // Each drop's depth under its trough, over the closes' arrows.
    c.textAlign = "center";
    const range = this.chart?.timeScale().getVisibleLogicalRange();
    const room = this.shown === null || (!!range && focused(this.points, this.shown, range.from, range.to));
    inPlot(c, this.plot(), bitmapSize.width, vr, () => {
      for (const e of room ? this.drops : []) {
        const x = this.x(e.to), v = this.valueAt(e.to), y = v === null ? null : series.priceToCoordinate(v);
        if (x === null || y === null || !this.inView(x)) continue;
        const text = pct(e.depth), at = (y + 12) * vr;
        label(text, x * hr, at, look.bracket);
      }
    });
    c.restore();
  }
}
