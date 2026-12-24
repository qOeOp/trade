import { Fragment } from "react";
import { Skeleton } from "../../ui/Missing";

// The chart's outline, made up: a ridge of peaks, each its place, height and its left and right slopes (shares of the
// width; height in % of the plot), with a fine unevenness over them. RIDGE is its points' distances from the top (%).
const PEAKS = [[0.07, 24, 0.04, 0.03], [0.2, 46, 0.06, 0.045], [0.31, 20, 0.03, 0.035], [0.45, 58, 0.07, 0.05], [0.57, 26, 0.03, 0.03], [0.7, 50, 0.05, 0.06], [0.84, 30, 0.04, 0.035], [0.95, 44, 0.05, 0.06]] as const;
const CANDLES = 24, STEPS = CANDLES * 9;
const RIDGE = Array.from({ length: STEPS + 1 }, (_, i) => {
  const x = i / STEPS, high = Math.max(...PEAKS.map(([at, h, left, right]) => h * Math.exp(-((Math.abs(x - at) / (x < at ? left : right)) ** 1.25))));
  return 78 - high + 1.3 * Math.sin(i * 0.83) + 0.9 * Math.sin(i * 1.71 + 1) + 1.6 * Math.sin(i * 0.31 + 2);
});
const CLOSES = RIDGE.filter((_, i) => i % 9 === 0);
const along = (y: (ridge: number) => string) => RIDGE.map((v, i) => `${(i / STEPS) * 100}% ${y(v)}`);
/** The outline as a shape: the ridge itself, 3px deep (thinner to the eye on its slopes), or all that is under it. */
const LINE = `polygon(${[...along((v) => `${v}%`), ...along((v) => `calc(${v}% + 3px)`).reverse()].join()})`;
const UNDER = `polygon(${[...along((v) => `${v}%`), "100% 100%", "0% 100%"].join()})`;

/** A run's chart being read, laid out as the chart that takes its place. `equity`: the readout row, then the drawdown band
 *  along the top, the line over its fading fill and the exposure's band at the foot; `candles`: the readout over the chart, candles and
 *  their volume. Both with the value axis on the right and the time axis under it. */
export const ChartSkeleton = ({ kind, note }: { kind: "equity" | "candles"; note?: string | null }) => {
  const equity = kind === "equity";
  return (
    <div role="status" aria-label={note ?? "Loading chart"} className="relative flex h-full min-h-0 flex-col gap-3 pb-1">
      <div className={`flex min-h-5 flex-wrap items-center gap-x-3 gap-y-1 text-small ${equity ? "@max-md/page:order-last" : "absolute inset-x-0 top-0.5"}`}>
        <Skeleton className="w-16" /><Skeleton className="w-32" /><Skeleton className="w-16" /><Skeleton className="w-20" /><Skeleton className="w-20" />
        {note && <span className="ml-auto truncate text-fg-faint">{note}</span>}
      </div>
      <div aria-hidden="true" className="relative min-h-0 flex-1">
        <div className="absolute inset-0 bottom-7 right-18">
          {[25, 40, 55, 70].map((y) => (
            <div key={y} className="absolute inset-x-0 border-t border-grid" style={{ top: `${y}%` }}><Skeleton className="absolute -top-1 left-full ml-2 w-12" /></div>
          ))}
          {equity ? <>
            <div className="skeleton absolute inset-x-0 top-1 h-0.5" />
            <div className="skeleton absolute inset-x-0 top-3 h-[12%] opacity-30" />
            <div className="skeleton absolute inset-x-0 bottom-[12%] top-[14%] opacity-50" style={{ clipPath: UNDER, maskImage: "linear-gradient(to bottom, black 20%, transparent 96%)" }} />
            <div className="skeleton absolute inset-x-0 bottom-[12%] top-[14%]" style={{ clipPath: LINE }} />
            <div className="skeleton absolute inset-x-0 bottom-0 h-5 opacity-30" />
          </> : CLOSES.slice(1).map((y, i) => {
            const open = CLOSES[i]!, top = Math.min(open, y), body = Math.abs(open - y), at = { left: `${((i + 0.2) / CANDLES) * 100}%`, width: `${60 / CANDLES}%` };
            return <Fragment key={i}>
              <span className="absolute border-l border-line-strong" style={{ left: `${((i + 0.5) / CANDLES) * 100}%`, top: `${top - 4}%`, height: `${body + 8}%` }} />
              <span className="skeleton absolute" style={{ ...at, top: `${top}%`, height: `${body}%` }} />
              <span className="skeleton absolute bottom-[4%] opacity-30" style={{ ...at, height: `${2 + body / 3}%` }} />
            </Fragment>;
          })}
        </div>
        <div className="absolute bottom-2 left-0 right-18 flex justify-around">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="w-10" />)}</div>
      </div>
    </div>
  );
};
