// The run's price levels on a contract chart, drawn as one series primitive so they move with the
// price scale, as TradingView draws a position line: a chip at each level's left end, flush with the pane's
// left edge so its line starts where the chip ends, naming it in
// segments split by short hairlines (the position's side, size and open P&L; an order's name and what
// it books if hit) and its tag on the value axis (orders keep the series' own dashed price lines, the
// position has none: its trade box shows it), and for a level outside the visible range a chip pinned
// at the pane's edge. The last price has a tag of its own, drawn here rather than by the series (whose
// tag follows the last candle in view), so it is the run's last price however far back the view is,
// pinned at the edge while that price is off the scale. Tags and chips share one stacking, in price
// order a pitch apart and pushed away from the last price's tag, which never moves, so no two overlap
// and each chip sits level with its tag, as tall as it and on the same device pixels (Lightweight
// Charts' axis label: the font's size and 2.5/12 of it above and below, its middle snapped as the
// chart snaps it). While the run is live the last price's tag has a second one just under it, in the same
// colours, as TradingView's countdown: the time left in the candle forming now.
import type { Rect } from "./tradeMarks";
import type { IChartApi, IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesApi, ISeriesPrimitive, ISeriesPrimitiveAxisView,
  SeriesAttachedParameter, SeriesType, Time } from "lightweight-charts";

export type Part = { text: string; color: string };
export type Level = {
  id: string; price: number; color: string; parts: readonly Part[];
  /** Pinned at the edge when out of range: the words after the arrow, and the price on the axis with
   *  the tag's colours. */
  pinned: string; axis: string; tag: string; tagText: string;
  /** Whether the series draws the level's dashed line (an order's; the position has none). */
  line: boolean;
  /** The last price's tag colours while it is pinned at an edge, a tint unlike a solid tag on the scale. */
  edge?: { tag: string; tagText: string };
};
type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];
type Scope = Parameters<Parameters<Target["useBitmapCoordinateSpace"]>[0]>[0];
type Placed = { level: Level; y: number; edge: "top" | "bottom" | null; anchor: boolean };
const CHIP_H = 17, PITCH = 20;  // px: a chip's height (an axis tag's at the chart's 12px); the least distance between two middles
const TAG_HALF = CHIP_H / 2, FOOT = 4;  // px: half an axis tag's height; a pinned tag's least distance from the pane's foot
const INSET = 10, LEFT = 0, PAD = 7, GAP = 8;  // px: a pinned chip's distance from the pane's top or foot; a chip's from its left edge

export class Levels implements ISeriesPrimitive<Time> {
  private series: ISeriesApi<SeriesType> | null = null;
  private chart: IChartApi | null = null;
  private redraw: (() => void) | null = null;
  private levels: readonly Level[] = [];
  private style = { island: "", font: "" };
  private last: Level | null = null;
  private below: string | null = null;
  private crossY: number | null = null;
  private drawn: Rect[] = [];

  /** Where the chips were last drawn (px), for the trades' tags to keep clear of. */
  chips(): readonly Rect[] { return this.drawn; }

  /** The levels, their chips' style, and the last price as a level with no chip. */
  set(levels: readonly Level[], style: { island: string; font: string }, last: Level | null): void {
    Object.assign(this, { levels, style, last });
    this.redraw?.();
  }

  /** The crosshair's value-axis label at `y` (px), or none: a tag it would half cover is hidden meanwhile. */
  cross(y: number | null): void {
    if (y === this.crossY) return;
    this.crossY = y;
    this.redraw?.();
  }

  /** The text under the last price's tag, or none. */
  countdown(text: string | null): void {
    if (text === this.below) return;
    this.below = text;
    this.redraw?.();
  }

  attached({ chart, series, requestUpdate }: SeriesAttachedParameter<Time>): void { Object.assign(this, { chart, series, redraw: requestUpdate }); }
  detached(): void { Object.assign(this, { chart: null, series: null, redraw: null }); }
  paneViews(): readonly IPrimitivePaneView[] { return [{ zOrder: () => "top", renderer: () => ({ draw: (target: Target) => this.draw(target) }) }]; }

  /** Each level's place, top to bottom (the last price's marked as the anchor): on its price, or pinned
   *  at the top or the bottom edge, then stacked a pitch apart away from the last price. */
  private placed(): Placed[] {
    const series = this.series, foot = this.chart?.paneSize(0).height ?? 0;
    if (!series || !foot) return [];
    const placed = this.levels.flatMap((level): Placed[] => {
      const y = series.priceToCoordinate(level.price);
      if (y === null) return [];
      if (y < CHIP_H / 2) return [{ level, y: INSET + CHIP_H / 2, edge: "top", anchor: false }];
      if (y > foot - CHIP_H / 2) return [{ level, y: foot - INSET - CHIP_H / 2, edge: "bottom", anchor: false }];
      return [{ level, y, edge: null, anchor: false }];
    });
    const last = this.last && series.priceToCoordinate(this.last.price);
    if (this.last && last != null) {
      const y = Math.min(foot - TAG_HALF - FOOT, Math.max(TAG_HALF, last));
      placed.push({ level: this.last, y, edge: y > last ? "top" : y < last ? "bottom" : null, anchor: true });
    }
    placed.sort((a, b) => a.y - b.y);
    const at = placed.map((p) => p.y), last1 = placed.length - 1;
    const anchor = Math.max(0, placed.findIndex((p) => p.anchor)), fixed = placed[anchor]?.anchor === true;
    // Below the last price's tag, the countdown's room too.
    const room = (i: number) => (i === anchor + 1 && placed[anchor]?.anchor && this.counted(placed[anchor]!) ? CHIP_H : 0);
    const up = () => { for (let i = anchor - 1; i >= 0; i--) placed[i]!.y = Math.min(placed[i]!.y, placed[i + 1]!.y - PITCH); };
    const down = () => { for (let i = anchor + 1; i <= last1; i++) placed[i]!.y = Math.max(placed[i]!.y, placed[i - 1]!.y + PITCH + room(i)); };
    up();
    down();
    // A stack pushed past the pane's top or foot (several levels pinned there) comes back from that edge, the last
    // price's tag staying where it is; only a pane with no room for them all leaves some past it.
    const top = Math.min(INSET + CHIP_H / 2, at[0] ?? 0), bottom = Math.max(foot - INSET - CHIP_H / 2, at[last1] ?? 0);
    for (let i = 0; i < anchor; i++) placed[i]!.y = Math.max(placed[i]!.y, i === 0 ? top : placed[i - 1]!.y + PITCH);
    for (let i = last1; i > (fixed ? anchor : -1); i--) placed[i]!.y = Math.min(placed[i]!.y, i === last1 ? bottom : placed[i + 1]!.y - PITCH - room(i + 1));
    if (fixed) { up(); down(); }
    return placed;
  }

  /** Whether the last price's tag has the countdown under it: not while it is pinned at an edge. */
  private counted = (p: Placed) => this.below !== null && p.edge === null;

  /** Where the axis tags sit (the last price's and its countdown's included), so the value ticks can give way to them. */
  tags(): number[] { return this.placed().flatMap((p) => (p.anchor && this.counted(p) ? [p.y, p.y + CHIP_H] : [p.y])); }

  priceAxisViews(): readonly ISeriesPrimitiveAxisView[] {
    return this.placed().flatMap((p) => {
      const { level, y, edge, anchor } = p;
      // The last price off the scale: an arrow to where it is, in a tint.
      const off = anchor && edge && level.edge, text = off ? `${edge === "top" ? "↑" : "↓"} ${level.axis}` : level.axis;
      const view = (at: number, words: string): ISeriesPrimitiveAxisView => ({ coordinate: () => at, fixedCoordinate: () => at, text: () => words,
        textColor: () => (off ? off.tagText : level.tagText), backColor: () => (off ? off.tag : level.tag), visible: () => this.crossY === null || Math.abs(this.crossY - at) >= CHIP_H, tickVisible: () => false });
      // The countdown padded to the price's length, so both tags are one width (the font is monospaced).
      const pad = Math.max(0, text.length - (this.below?.length ?? 0)), below = `${" ".repeat(pad >> 1)}${this.below}${" ".repeat(pad - (pad >> 1))}`;
      return anchor && this.counted(p) ? [view(y, text), view(y + CHIP_H, below)] : [view(y, text)];
    });
  }

  private draw(target: Target): void {
    target.useBitmapCoordinateSpace((scope) => {
      scope.context.font = this.style.font.replace(/(\d+)px/, (_, n: string) => `${Number(n) * scope.verticalPixelRatio}px`);
      scope.context.textBaseline = "middle";
      this.drawn = [];
      for (const { level, y, edge, anchor } of this.placed()) if (!anchor) this.chip(scope, level, edge, y);
    });
  }

  private chip({ context: c, horizontalPixelRatio: hr, verticalPixelRatio: vr }: Scope, level: Level, edge: Placed["edge"], y: number): void {
    const arrow = edge ? 11 : 0, line = Math.max(1, Math.floor(hr));
    const parts = edge ? [{ text: level.pinned, color: level.color }] : level.parts;
    const widths = parts.map((p) => c.measureText(p.text).width / hr);
    const w = Math.round((PAD * 2 + arrow + widths.reduce((a, b) => a + b, 0) + GAP * (parts.length - 1)) * hr), left = Math.round(LEFT * hr);
    // As the chart places an axis label: its middle snapped, its height made odd or even with the tick.
    const tick = Math.max(1, Math.floor(vr)), mid = Math.round(y * vr) - Math.floor(vr * 0.5);
    let h = Math.round(CHIP_H * vr);
    if (h % 2 !== tick % 2) h += 1;
    const top = Math.floor(mid + tick / 2 - h / 2), cy = top + h / 2;
    this.drawn.push({ x: LEFT, y: top / vr, w: w / hr, h: h / vr });
    c.beginPath();
    c.roundRect(left + line / 2, top + line / 2, w - line, h - line, 4 * hr);
    c.fillStyle = this.style.island;
    c.fill();
    Object.assign(c, { strokeStyle: level.color, lineWidth: line });
    c.stroke();
    let x = (LEFT + PAD) * hr;
    if (edge) {
      // A small filled triangle pointing to where the level is.
      const s = edge === "top" ? 1 : -1;
      c.beginPath();
      c.moveTo(Math.round(x), cy + 3 * s * vr);
      c.lineTo(Math.round(x + 7 * hr), cy + 3 * s * vr);
      c.lineTo(Math.round(x + 3.5 * hr), cy - 3 * s * vr);
      c.closePath();
      c.fillStyle = level.color;
      c.fill();
      x += arrow * hr;
    }
    parts.forEach((p, i) => {
      if (i) {
        // A short hairline between segments, in the level's colour.
        c.globalAlpha = 0.35;
        c.fillStyle = level.color;
        c.fillRect(Math.round(x - (GAP / 2) * hr), Math.round(cy - 5 * vr), line, Math.round(10 * vr));
        c.globalAlpha = 1;
      }
      c.fillStyle = p.color;
      c.fillText(p.text, Math.round(x), Math.round(cy));
      x += (widths[i]! + GAP) * hr;
    });
  }
}
