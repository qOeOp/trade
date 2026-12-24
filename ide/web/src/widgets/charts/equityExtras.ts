// What the Equity chart shows beside equity and its layers (equityReadings.ts): what fees and funding
// took as a raised band over the line and the open profit and loss as a filled block between the balance
// and the line, and on request an equal-weight buy and hold of the run's contracts and a backtest's
// equal-weight basket as faint lines (equityFills.ts),
// both in the value axis's fit as far as `reach` lets them; and the gross exposure as an indicator in a band of
// its own along the
// pane's foot (below the day bars), a faint indigo step area on a scale of its own from none to all of
// equity (or more, with leverage), as the candle charts lay volume. The run's events are not flagged here:
// they are in Events, and on each contract's chart.
import { BaselineSeries, LineType, type AutoscaleInfo, type IChartApi, type ISeriesApi, type LogicalRange, type UTCTimestamp } from "lightweight-charts";
import type { Reading } from "../../model/equityReadings";
import { EquityFills, type FillsLook } from "./equityFills";
import type { ReferenceLook } from "./equityReferences";
import type { EquityPoint } from "./equityPlace";
import type { Plot } from "./equityZones";

type ExtrasLook = { fills: FillsLook; hold: ReferenceLook; basket: ReferenceLook; exposure: string; exposureFill: string };
type Shown = { points: readonly EquityPoint[]; readings: ReadonlyMap<number, Reading>; hold: boolean; basket: boolean; look: ExtrasLook };
const BAND = 30;  // px: the exposure's band at full scale
const quiet = { lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false };

export class EquityExtras {
  private plot: () => Plot = () => ({ top: 0, bottom: 0 });
  private readonly fills = new EquityFills(() => this.plot());
  private s: { exposure: ISeriesApi<"Baseline"> } | null = null;
  private shown: Shown | null = null;
  private exposures: (number | null)[] = [];
  private maxExposure = 1;
  private applied = "";

  /** Adds its series to `chart`, its fills to the equity series, drawn inside `plot` (equityZones.ts). */
  attach(chart: IChartApi, equity: ISeriesApi<"Line">, plot: () => Plot): this {
    this.plot = plot;
    // Its own scale, hidden, from none to all of equity or the most it reached, fitted to its band (px) at
    // the foot; filled from none up, so a flat stretch shows nothing.
    const exposure = chart.addSeries(BaselineSeries, { ...quiet, lineWidth: 1, lineType: LineType.WithSteps, priceScaleId: "exposure",
      baseValue: { type: "price", price: 0 }, bottomLineColor: "transparent", bottomFillColor1: "transparent", bottomFillColor2: "transparent",
      autoscaleInfoProvider: (base: () => AutoscaleInfo | null) => {
        const h = chart.paneSize(0).height;
        return { priceRange: { minValue: 0, maxValue: Math.max(base()?.priceRange?.maxValue ?? 0, 1) }, margins: { above: Math.max(0, h - BAND), below: 0 } };
      } });
    exposure.priceScale().applyOptions({ scaleMargins: { top: 0, bottom: 0 } });
    equity.attachPrimitive(this.fills);
    this.s = { exposure };
    return this;
  }

  set(shown: Shown): void {
    const s = this.s, { points, readings, look } = shown;
    this.shown = shown;
    if (!s) return;
    const data = (pick: (r: Reading) => number | null) => points.flatMap((p) => {
      const v = readings.get(p.minute ?? p.time), value = v ? pick(v) : null;
      return value === null ? [] : [{ time: p.time as UTCTimestamp, value }];
    });
    // Options only when they change: each is a full update, and with the step changing faster than the
    // chart draws it would recolour bars that are no longer there.
    const key = [look.exposure, look.exposureFill].join();
    if (key !== this.applied) {
      this.applied = key;
      s.exposure.applyOptions({ topLineColor: look.exposure, topFillColor1: look.exposureFill, topFillColor2: look.exposureFill });
    }
    this.exposures = points.map((p) => readings.get(p.minute ?? p.time)?.exposure ?? null);
    this.maxExposure = this.exposures.reduce<number>((m, v) => (v !== null && v > m ? v : m), 1);
    this.fills.set(points, readings, look.fills, shown.hold ? look.hold : null, shown.basket ? look.basket : null);
    s.exposure.setData(data((r) => r.exposure));
  }

  /** The reference lines (equityFills.ts), to attach between what they are drawn over and the equity line. */
  readonly references = this.fills.references;

  /** Equity's range in view widened to take in the costs' band and the buy and hold's and basket's outer bands (equityFills). */
  reach(range: AutoscaleInfo["priceRange"], view: LogicalRange | null): AutoscaleInfo["priceRange"] { return this.fills.reach(range, view); }

  /** How much of the foot the visible exposure actually takes (px), for the day bars and plot to sit above. */
  foot(view: LogicalRange | null = null): number {
    if (!this.shown?.readings.size || !this.exposures.length) return 0;
    const lo = Math.max(0, Math.floor(view?.from ?? 0)), hi = Math.min(this.exposures.length - 1, Math.ceil(view?.to ?? this.exposures.length - 1));
    let peak = 0;
    for (let i = lo; i <= hi; i++) { const v = this.exposures[i]; if (v != null && v > peak) peak = v; }
    return peak > 0 ? Math.ceil((peak / this.maxExposure) * BAND) + 2 : 2;
  }

  destroy(): void { this.s = null; }
}
