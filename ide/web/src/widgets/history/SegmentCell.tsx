import type { ReactNode } from "react";
import { pct, plural, ratio } from "../../lib/format";
import type { HistoryCell, HistoryLine, HistoryRow } from "../../lib/historyApi";
import { counted, metricStep, NOT_RUN, notRun, passesGate, supersededWords, unreadLabel, type Metric } from "../../model/history";
import { cellAt, type Column } from "../../model/historyLine";
import { causeSentences, holdoutYear, tileCause } from "../../model/historyReading";
import { showToolWindow } from "../../state/shell";
import { openTrial } from "../../state/stage";
import { HistoryTile } from "../../ui/HistoryTile";
import { Tip } from "../../ui/Tip";
import type { Picked } from "./LinePanels";

const KIND: Record<HistoryCell["kind"], string> = { veto: "Veto year", control: "Development period, replayed", holdout: "Holdout",
                                                    forward: "Forward", development: "Development period (the research run)" };
const day = (iso: string) => iso.slice(0, 10);
/** A tile's two lines: the annual return over the drawdown, or the Sharpe over the return when the Sharpe is shown. */
const shown = (metric: Metric, m: NonNullable<HistoryCell["measures"]>) => (metric === "sharpe_365"
  ? <><span>{ratio(m.sharpe_365)}</span><span className="text-small opacity-80">{pct(m.annual_return)}</span></>
  : <><span>{pct(m.annual_return)}</span><span className="text-small opacity-80">DD {pct(m.mark_max_drawdown)}</span></>);

/** What a cell's hover says: its segment and dates, and for a passed run its trades, win rate and readings. */
function tip(cell: HistoryCell, row: HistoryRow, column: Column, shortDays: number): ReactNode {
  const m = cell.measures;
  return (
    <div className="space-y-0.5">
      <p className="font-semibold">{KIND[cell.kind]}{column.kind === "veto" ? ` ${column.label}` : ""} · trial {cell.trial_id}</p>
      <p>{day(cell.trade_start)} to {day(cell.trade_end)} UTC{cell.short ? ` · under ${shortDays} days, ${cell.whole_year ? "its drawdown alone counted" : "counted in no summary"}` : ""}</p>
      {cell.kind === "veto" && !cell.whole_year && !cell.short && <p>Part of the year: the rest is before the market</p>}
      {cell.cut && <p>Cut: it ends before the holdout's end or the market's, so it counts in no verdict</p>}
      {m ? <>
        <p>Annual return {pct(m.annual_return)} · max drawdown {pct(m.mark_max_drawdown)} · Sharpe {ratio(m.sharpe_365)}</p>
        <p>{m.cycles == null ? "Trades unknown" : plural(m.cycles, "trade")} · win rate {pct(m.plan_win_rate)}</p>
      </> : <p>{cell.untradable ? "No contract held the declared warm-up at any time in the segment: nothing to trade, counted in no summary" : cell.status === "invalid" ? "The run is invalid: no readings" : "No run yet"}</p>}
      {causeSentences(cell.causes).map((c) => <p key={c}>{c}</p>)}
      {supersededWords(cell) && <p>{supersededWords(cell)}</p>}
      {cell.kind === "development" && row.control_reproduces !== null &&
        <p>{row.control_reproduces ? "Its replay at closing reproduced it exactly" : "Its replay at closing differs: the row has no verdict"}</p>}
      {cell.kind === "development" && notRun(row, "development") && <p>Not replayed at closing: its holdout failed its gate</p>}
      {row.candidate && <p className="text-fg-faint">{row.candidate} · click to show it in Details</p>}
    </div>
  );
}

/** A segment the row has no run of: an empty hairline slot, why in its tip. */
const Absent = ({ td, why }: { td: string; why: string }) =>
  <td className={td}><Tip content={why}><div className="h-10 rounded-xs border border-card-border" /></Tip></td>;
/** Why a column's slot is empty, one line. */
const EMPTY: Record<Column["kind"], string> = {
  veto: "No run this year: the contracts were not listed, or the year is in another segment",
  forward: "No forward part: the holdout reaches the market's end", holdout: "No holdout run registered for this participant",
  holdout_year: "No reading for this year: the holdout has none here", development: "No research run",
};

/** A holdout year's tile (report/history.py's `years`): its annual return over its daily-close drawdown, coloured like
 *  the others but never starred, since no verdict reads a year of the holdout alone. */
function YearCell({ row, index, metric, shortDays, td }: { row: HistoryRow; index: number; metric: Metric; shortDays: number; td: string }) {
  const y = holdoutYear(row, index);
  if (!y) return <Absent td={td} why={EMPTY.holdout_year} />;
  const step = metric === "sharpe_365" ? null : metricStep(metric, { annual_return: y.annual_return, mark_max_drawdown: y.close_drawdown, sharpe_365: null });
  return (
    <td className={td}>
      <div><Tip content={<div className="space-y-0.5"><p className="font-semibold">Holdout, year {index + 1} from {y.label} · {plural(y.days, "day")}</p>
        <p>{pct(y.annual_return)} a year · drawdown {pct(y.close_drawdown)} on daily closes (the mark drawdown is sealed for the whole holdout alone)</p>
        {y.short && <p>Under {shortDays} days: annualised from a short stub, greyed as other short segments</p>}
        <p>Read in no verdict: the holdout's verdict reads both years together</p></div>}>
        <HistoryTile step={y.short ? null : step} quiet={false} short={y.short === true} passes={false} partial={false}>
          <span>{pct(y.annual_return)}</span><span className="text-small opacity-80">DD {pct(y.close_drawdown)}</span></HistoryTile>
      </Tip></div>
    </td>
  );
}

/** One segment tile: the chosen metric in its own colour, a star when a segment the verdict reads passes its gate, grey when it is too short to count, muted when no verdict reads it (a cut holdout), "Invalid" over
 *  its cause in the fail colour, and an empty slot when the row has no run there; it fills its cell; the `first` tile column opens with a
 *  rule. */
export function SegmentCell({ row, column, line, metric, shortDays, picked, first }: {
  row: HistoryRow; column: Column; line: HistoryLine; metric: Metric; shortDays: number; picked: Picked; first: boolean;
}) {
  const td = first ? "border-l border-line-strong p-0.5 pl-1" : "p-0.5";
  if (column.kind === "holdout_year") return <YearCell row={row} index={column.index ?? 0} metric={metric} shortDays={shortDays} td={td} />;
  const cell = cellAt(row, column);
  if (!cell) return <Absent td={td} why={notRun(row, column.kind === "veto" ? column.label : column.kind) ? NOT_RUN : EMPTY[column.kind]} />;
  const m = cell.measures, traded = !!m && m.cycles !== 0, invalid = !m && cell.status === "invalid" && !cell.untradable;
  const text = invalid ? <><span>Invalid</span>{tileCause(cell.causes) && <span className="text-small">{tileCause(cell.causes)}</span>}</>
    : !m ? unreadLabel(cell) : !traded ? "No trades" : shown(metric, m);
  const version = row.candidate, quiet = !counted(cell) || !traded;
  return (
    <td className={td}>
      <div><Tip content={tip(cell, row, column, shortDays)}>
        <HistoryTile step={quiet ? null : metricStep(metric, m!)} quiet={quiet} short={cell.short} invalid={invalid}
                     passes={passesGate(cell)} partial={cell.kind === "veto" && !cell.whole_year && !cell.short}
                     picked={version !== null && picked.version === version && picked.trial === cell.trial_id} label={`Show trial ${cell.trial_id} in Details`}
                     onPick={version === null ? undefined : () => { openTrial(line.line, version, cell.trial_id); showToolWindow("inspector", "right"); }}>{text}</HistoryTile>
      </Tip></div>
    </td>
  );
}
