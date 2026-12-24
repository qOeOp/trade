import { Fragment } from "react";
import { Skeleton } from "../../ui/Missing";

// The heights a chart's outline passes through (% from the plot's top): made up, ending where it began, so it says nothing of a result.
const LINE = [52, 44, 48, 36, 41, 30, 38, 34, 47, 42, 55, 50, 62, 54, 66, 60, 70, 61, 64, 52, 57, 46, 50, 43, 52];

const edge = (down: number) => LINE.map((y, i) => `${(i / 24) * 100}% calc(${y}% + ${down}px)`);  // the line's upper edge, or `down` px under it

/** A run's chart being read, laid out as the chart that takes its place. `equity`: the readout row, then the drawdown band
 *  along the top, the line and the exposure's band at the foot; `candles`: the readout over the chart, candles and
 *  their volume. Both with the value axis on the right and the time axis under it. */
export const ChartSkeleton = ({ kind, note }: { kind: "equity" | "candles"; note?: string | null }) => {
  const equity = kind === "equity";
  return (
    <div role="status" aria-label={note ?? "Loading chart"} className="relative flex h-full min-h-0 flex-col gap-3 pb-1">
      <div className={`flex min-h-5 items-center gap-3 text-small ${equity ? "" : "absolute inset-x-0 top-0.5"}`}>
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
            <div className="skeleton absolute inset-x-0 bottom-[12%] top-[14%]" style={{ clipPath: `polygon(${[...edge(0), ...edge(2).reverse()].join()})` }} />
            <div className="skeleton absolute inset-x-0 bottom-0 h-5 opacity-30" />
          </> : LINE.slice(1).map((y, i) => {
            const open = LINE[i]!, top = Math.min(open, y), at = { left: `${((i + 0.2) / 24) * 100}%`, width: `${(0.6 / 24) * 100}%` };
            return <Fragment key={i}>
              <span className="absolute border-l border-line-strong" style={{ left: `${((i + 0.5) / 24) * 100}%`, top: `${top - 4}%`, height: `${Math.abs(open - y) + 8}%` }} />
              <span className="skeleton absolute" style={{ ...at, top: `${top}%`, height: `${Math.abs(open - y)}%` }} />
              <span className="skeleton absolute bottom-[4%] opacity-30" style={{ ...at, height: `${2 + Math.abs(open - y)}%` }} />
            </Fragment>;
          })}
        </div>
        <div className="absolute bottom-2 left-0 right-18 flex justify-around">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="w-10" />)}</div>
      </div>
    </div>
  );
};
