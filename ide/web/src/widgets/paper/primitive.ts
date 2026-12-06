// What every series primitive on the charts here shares: the chart, series and redraw it is attached with
// (lightweight-charts calls attached/detached), the bitmap scope it draws in, and a pane view drawing in it.
import type { IChartApi, IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesApi, ISeriesPrimitive, SeriesAttachedParameter, SeriesType,
  Time } from "lightweight-charts";

export type Scope = Parameters<Parameters<Parameters<IPrimitivePaneRenderer["draw"]>[0]["useBitmapCoordinateSpace"]>[0]>[0];

/** A pane view at `zOrder` whose renderer draws in the pane's bitmap scope. */
export const paneView = (zOrder: "bottom" | "normal" | "top", draw: (s: Scope) => void): IPrimitivePaneView =>
  ({ zOrder: () => zOrder, renderer: () => ({ draw: (target) => target.useBitmapCoordinateSpace(draw) }) });

export abstract class Primitive implements ISeriesPrimitive<Time> {
  protected chart: IChartApi | null = null;
  protected series: ISeriesApi<SeriesType> | null = null;
  protected redraw: (() => void) | null = null;

  attached({ chart, series, requestUpdate }: SeriesAttachedParameter<Time>): void { Object.assign(this, { chart, series, redraw: requestUpdate }); }
  detached(): void { Object.assign(this, { chart: null, series: null, redraw: null }); }
  abstract paneViews(): readonly IPrimitivePaneView[];
}
