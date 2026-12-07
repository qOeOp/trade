// Where each trade closed on the equity chart, as one series primitive: an arrow off the line at the close,
// up from below it in the profit colour when the trade made money, down from above it in the loss colour
// when it lost (arrowMark.ts), clear of the line across its width, so it sits off the leg that led there; one nearer the last drawn than an arrow's width is left out, and all of them
// while they are no further apart than SPARSE px on average. Each arrow is a hover target (`close:<id>`,
// its trade's id) a click on which picks its trade in the trades list.
import type { IPrimitivePaneView, PrimitiveHoveredItem } from "lightweight-charts";
import { paneView, Primitive, type Scope } from "./primitive";
import { arrowAt, drawArrow } from "./arrowMark";
import type { EquityPoint } from "./equityLayers";
import { lineReach, valueAt, xAt } from "./equityPlace";
import type { Plot } from "./equityZones";
import type { Rect } from "./tradeMarks";

export type Close = { id: string; time: number; pnl: number };
type ClosesLook = { up: string; down: string; halo: string };

const OFF = 3, SPARSE = 16;  // px: an arrow's tip off the line, the least average spacing the arrows show at

export class EquityCloses extends Primitive {
  private points: readonly EquityPoint[] = [];
  private closes: readonly Close[] = [];
  private look: ClosesLook | null = null;
  private hits: (Rect & { id: string })[] = [];

  set(points: readonly EquityPoint[], closes: readonly Close[], look: ClosesLook): void {
    Object.assign(this, { points, closes, look });
    this.redraw?.();
  }

  /** `plot`: where the arrows are drawn (equityZones.ts); one that is not wholly inside it is left out. */
  constructor(private readonly plot: () => Plot) { super(); }

  paneViews(): readonly IPrimitivePaneView[] {
    return [paneView("top", (s) => this.draw(s))];
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    const hit = this.hits.find((h) => x >= h.x && x <= h.x + h.w && y >= h.y && y <= h.y + h.h);
    return hit ? { externalId: `close:${hit.id}`, zOrder: "top", cursorStyle: "pointer" } : null;
  }

  private draw({ context: c, bitmapSize, horizontalPixelRatio: hr, verticalPixelRatio: vr }: Scope): void {
    const { look, series, chart } = this, width = bitmapSize.width / hr, plot = this.plot();
    this.hits = [];
    if (!look || !series || !chart) return;
    const placed = this.closes.flatMap((k) => {
      const x = xAt(this.points, chart.timeScale(), k.time), v = valueAt(this.points, k.time), y = v === null ? null : series.priceToCoordinate(v);
      return x === null || y === null || x < 0 || x > width ? [] : [{ k, x, y }];
    }).sort((a, b) => a.x - b.x);
    if (!placed.length || width / placed.length < SPARSE) return;
    let last = -Infinity;
    for (const { k, x, y } of placed) {
      // Clear of the line across the arrow's width: below its lowest there for a gain, above its highest for a loss.
      const up = k.pnl >= 0, half = arrowAt(x, y, up).rect.w / 2;
      const [top, bottom] = lineReach(this.points, chart.timeScale(), (v) => series.priceToCoordinate(v), x - half, x + half) ?? [y, y];
      const mark = arrowAt(x, up ? Math.max(y, bottom) + OFF : Math.min(y, top) - OFF, up);
      if (x - last < mark.rect.w + 1 || mark.rect.y < plot.top || mark.rect.y + mark.rect.h > plot.bottom) continue;
      last = x;
      drawArrow(c, mark, up ? look.up : look.down, look.halo, hr, vr);
      this.hits.push({ id: k.id, ...mark.rect });
    }
  }
}
