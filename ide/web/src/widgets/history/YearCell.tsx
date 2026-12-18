import { MISSING, pct, plural } from "../../lib/format";
import type { HistoryRow } from "../../lib/historyApi";
import { metricStep, type Metric } from "../../model/history";
import { holdoutYear } from "../../model/historyReading";
import { HistoryTile } from "../../ui/HistoryTile";
import { Tip } from "../../ui/Tip";

/** A holdout year's tile (report/history.py's `years`): its annual return over its daily-close drawdown, coloured like
 *  the others but never starred, since no verdict reads a year of the holdout alone. */
export function YearCell({ row, index, metric }: { row: HistoryRow; index: number; metric: Metric }) {
  const y = holdoutYear(row, index);
  if (!y) return <td className="h-10 min-w-[4.75rem] px-1.5 text-center text-fg-ghost">{MISSING}</td>;
  const step = metric === "sharpe_365" ? null : metricStep(metric, { annual_return: y.annual_return, mark_max_drawdown: y.close_drawdown, sharpe_365: null, cycles: null, plan_win_rate: null });
  return (
    <td className="p-0.5">
      <Tip content={<div className="space-y-0.5"><p className="font-semibold">Holdout, year {index + 1} from {y.label} · {plural(y.days, "day")}</p>
        <p>{pct(y.annual_return)} a year · drawdown {pct(y.close_drawdown)} on daily closes (the mark drawdown is sealed for the whole holdout alone)</p>
        {y.short && <p>Under 90 days: annualised from a short stub, greyed as other short segments</p>}
        <p>Read in no verdict: the holdout's verdict reads both years together</p></div>}>
        <HistoryTile step={y.short ? null : step} quiet={false} short={y.short === true} meets={false} partial={false}>
          <span>{pct(y.annual_return)}</span><span className="text-small opacity-80">close DD {pct(y.close_drawdown)}</span></HistoryTile>
      </Tip>
    </td>
  );
}
