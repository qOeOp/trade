import { useMemo, useState, type ReactNode } from "react";
import { MISSING, pct, plural, ratio } from "../../lib/format";
import type { HistoryCell, HistoryLine, HistoryRow, HistorySummary } from "../../lib/historyApi";
import { cause, CAUSES_SAID, cellAt, counted, colourWords, columns, drawdownOf, drawdownTip, headerOrder, metricStep, noEdge, combinedTip, ordered, powerTip, sharpeTip, supersededWords, unreadLabel, type Cause, type Column, type Metric, type Order } from "../../model/history";
import { useHistory } from "../../state/history";
import { useResearchLines } from "../../state/researchLines";
import { showToolWindow } from "../../state/shell";
import { openTrial } from "../../state/stage";
import { DropdownChoice } from "../../ui/Dropdown";
import { HistoryTile } from "../../ui/HistoryTile";
import { InfoTip } from "../../ui/InfoTip";
import { Skeleton } from "../../ui/Missing";
import { NextSteps } from "../../ui/NextSteps";
import { SortHead } from "../../ui/SortHead";
import { LineHeader, PriorTip } from "./LineHeader";
import { LineSummary, PickedBar, usePicked, type Picked } from "./LinePanels";
import { Tip } from "../../ui/Tip";
import { Empty } from "../../ui/Waiting";

const SUMMARY_COLS = ["Whole yrs", "Profitable", "Median", "Worst", "Worst DD", "Sharpe UB", "DD surprise", "False alarm", "Verdict", "DSR"] as const;
/** The Verdict and DSR columns stick to the right edge while the table scrolls sideways: DSR at the edge in a fixed
 *  width, Verdict just left of it behind a gutter and a shadow over the columns passing under. The Participant column
 *  sticks to the left edge the same way. */
const STUCK: Partial<Record<(typeof SUMMARY_COLS)[number], string>> = {
  Verdict: "sticky right-24 border-l border-line bg-island pl-4 shadow-pinned-right", DSR: "sticky right-0 w-24 min-w-24 bg-island" };
const PINNED_LEFT = "sticky left-0 border-r border-line bg-island pl-2 pr-4 shadow-pinned-left";

const METRICS = [{ value: "annual_return", label: "Annual return" }, { value: "mark_max_drawdown", label: "Max drawdown" },
                 { value: "sharpe_365", label: "Sharpe" }] as const;
const ORDERS = [{ value: "development", label: "Development Sharpe" }, { value: "median", label: "Median whole-year return" },
                { value: "sharpe_upper", label: "Sharpe upper bound" }, { value: "holdout_return", label: "Holdout annual return" },
                { value: "holdout_sharpe", label: "Holdout Sharpe" }, { value: "holdout_drawdown", label: "Holdout max drawdown" }] as const;
type Causes = Cause | "all";
const CAUSES = [{ value: "all", label: "All" }, ...(Object.keys(CAUSES_SAID) as Cause[]).map((value) => ({ value, label: CAUSES_SAID[value][0] }))] as const;
const KIND: Record<HistoryCell["kind"], string> = { veto: "Veto year", control: "Development period, replayed", holdout: "Holdout",
                                                    forward: "Forward", development: "Development period (the research run)" };

const day = (iso: string) => iso.slice(0, 10);
const shown = (metric: Metric, m: NonNullable<HistoryCell["measures"]>) => (metric === "sharpe_365" ? ratio(m[metric]) : pct(m[metric]));

/** What a cell's hover says: its segment and dates, and for a passed run its trades, win rate and readings. */
function tip(cell: HistoryCell, row: HistoryRow, column: Column, shortDays: number): ReactNode {
  const m = cell.measures, drawn = drawdownOf(row, cell);
  return (
    <div className="space-y-0.5">
      <p className="font-semibold">{KIND[cell.kind]}{column.kind === "year" ? ` ${column.label}` : ""} · trial {cell.trial_id}</p>
      <p>{day(cell.trade_start)} to {day(cell.trade_end)} UTC{cell.short ? ` · under ${shortDays} days, ${cell.whole_year ? "its drawdown alone counted" : "counted in no summary"}` : ""}</p>
      {cell.kind === "veto" && !cell.whole_year && !cell.short && <p>Part of the year: the rest is before the market</p>}
      {cell.cut && <p>Cut: it ends before the holdout's end or the market's, so it counts in no verdict</p>}
      {m ? <>
        <p>Annual return {pct(m.annual_return)} · max drawdown {pct(m.mark_max_drawdown)} · Sharpe {ratio(m.sharpe_365)}</p>
        <p>{m.cycles == null ? "Trades unknown" : plural(m.cycles, "trade")} · win rate {pct(m.plan_win_rate)}</p>
      </> : <p>{cell.status === "invalid" ? "The run is invalid: no readings" : "No run yet"}</p>}
      {drawn && <p>Daily-close drawdown {pct(drawn.drawdown)} · 99% limit from the development run {pct(drawn.limit)}{drawn.surprise ? " · a surprise: it falsifies" : ""}</p>}
      {supersededWords(cell) && <p>{supersededWords(cell)}</p>}
      {cell.kind === "development" && row.control_reproduces !== null &&
        <p>{row.control_reproduces ? "Its replay at closing reproduced it exactly" : "Its replay at closing differs: the row has no verdict"}</p>}
      {row.candidate && <p className="text-fg-faint">Click to show it in Details</p>}
    </div>
  );
}

/** One heatmap cell: the chosen metric in its own colour, a warning mark when the segment's drawdown is a surprise
 *  (the drawdown rule falsifies on it), grey when it is too short to count, muted when no verdict reads it (a cut holdout), and words
 *  when there is nothing to read. */
function Cell({ cell, row, column, line, metric, shortDays, picked }: { cell: HistoryCell | null; row: HistoryRow; column: Column; line: HistoryLine; metric: Metric; shortDays: number; picked: Picked }) {
  const base = "h-7 min-w-[4.75rem] px-1.5 text-center tabular-nums";
  if (!cell) return <td className={`${base} text-fg-ghost`}><Tip content={column.kind === "forward" ? "No forward part: the holdout reaches the market's end"
    : column.kind === "year" ? "No run this year: the contracts were not listed, or the year is in another segment" : "No run"}><span>{MISSING}</span></Tip></td>;
  const m = cell.measures, traded = !!m && m.cycles !== 0;
  const text = !m ? unreadLabel(cell) : !traded ? "No trades" : shown(metric, m);
  const version = row.candidate, quiet = !counted(cell) || !traded;
  return (
    <td className="p-0.5">
      <Tip content={tip(cell, row, column, shortDays)}>
        <HistoryTile step={quiet ? null : metricStep(metric, m!)} quiet={quiet} short={cell.short}
                     surprise={drawdownOf(row, cell)?.surprise ?? false} partial={cell.kind === "veto" && !cell.whole_year && !cell.short}
                     picked={version !== null && picked.version === version && picked.trial === cell.trial_id} label={`Show trial ${cell.trial_id} in Details`}
                     onPick={version === null ? undefined : () => { openTrial(line.line, version, cell.trial_id); showToolWindow("inspector", "right"); }}>{text}</HistoryTile>
      </Tip>
    </td>
  );
}

/** The verdict in words: falsified in the misses colour; unfalsified plain, not in the pass colour, since the test
 *  accepts nothing; undecided faint. */
const Verdict = ({ state, tip: why }: { state: HistorySummary["state"]; tip: ReactNode }) => (
  <Tip content={why}><span className={state === "falsified" ? "text-misses-fg" : state === "unfalsified" ? "text-fg" : "text-fg-faint"}>
    {state === "falsified" ? "Falsified" : state === "unfalsified" ? "Not falsified" : "Undecided"}</span></Tip>
);

/** A row's summary as the command gives it: the veto years' counts and readings, the two falsification rules (the
 *  pooled Sharpe upper bound and the drawdown surprises), the Sharpe rule's false-alarm rate at a true Sharpe ratio of 1, the verdict, and, on every row with a
 *  reading, its holdout's Sharpe deflated at the line's participant count and, after a slash, at that count plus the
 *  line's earlier searches of the holdout. */
function Summary({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary, td = "px-2 text-right tabular-nums whitespace-nowrap";
  if (!s) return <td colSpan={10} className="px-2 text-misses-fg">Control replay differs from the research run: no verdict</td>;
  const veto = s.veto, f = s.falsification, dsr = s.holdout.deflated_sharpe, prior = s.holdout.deflated_sharpe_with_prior_trials, withPrior = line.discount?.trials_with_prior;
  const surprises = f.drawdowns.filter((d) => d.surprise).length, power = powerTip(s);
  return (
    <>
      <td className={td}>{veto.whole_years}</td>
      <td className={td}>{veto.profitable_years}</td>
      <td className={td}>{pct(veto.median_annual_return)}</td>
      <td className={td}>{pct(veto.worst_annual_return)}</td>
      <td className={td}>{pct(veto.worst_mark_max_drawdown)}</td>
      <td className={td}><Tip content={sharpeTip(s)}><span className={f.sharpe_upper == null ? "text-fg-faint" : f.sharpe_upper < 0 ? "text-misses-fg" : ""}>{ratio(f.sharpe_upper)}</span></Tip></td>
      <td className={td}><Tip content={drawdownTip(s)}><span className={surprises ? "text-misses-fg" : f.drawdowns.length ? "" : "text-fg-faint"}>{f.drawdowns.length ? `${surprises} of ${f.drawdowns.length}` : MISSING}</span></Tip></td>
      <td className={`${td} text-fg-muted`}>{power ? <Tip content={power}><span>{f.power!.sharpe_1 < 0.001 ? "<0.1%" : pct(f.power!.sharpe_1)}</span></Tip> : <span className="text-fg-faint">{MISSING}</span>}</td>
      <td className={`${td} ${STUCK.Verdict} font-semibold`}><Verdict state={s.state} tip={combinedTip(s)} /></td>
      <td className={`${td} ${STUCK.DSR} text-fg-muted`}>
        {dsr == null ? <span className="text-fg-faint">{MISSING}</span>
          : <Tip content={<PriorTip line={line} lead={`The holdout's deflated Sharpe with ${line.participants} participants as the trials: the probability its Sharpe beats the best of that many by luck${prior == null || withPrior == null ? "" : `; ${prior.toFixed(2)} with the ${withPrior} trials that include the earlier searches below`}`} />}>
            <span>{dsr.toFixed(2)}{prior != null && <span className="text-fg-faint"> / {prior.toFixed(2)}</span>}</span></Tip>}
      </td>
    </>
  );
}

/** The column header row (`Participant`, the shared segment columns and the summary columns, those that order the rows
 *  as sort buttons): once in the table's
 *  sticky `<thead>`, which stays at the top while scrolling, and again, not sticky, under each line's header strip so
 *  that line's rows read under their own labels. A sticky table cell is bounded by the whole table, not its `<tbody>`,
 *  so only the `<thead>` row may stick or every line's copy would pile up at the top. */
function ColumnHeads({ cols, pinned, metric, order, onOrder }: { cols: readonly Column[]; pinned: boolean; metric: Metric; order: Order; onOrder: (o: Order) => void }) {
  const th = "bg-island px-2 py-1 font-normal text-fg-faint whitespace-nowrap", z = pinned ? "z-30" : "z-10";
  const label = (id: string, text: string, align?: "right") => {
    const by = headerOrder(id, metric);
    return by ? <SortHead active={order === by} dir={by === "holdout_drawdown" ? "asc" : "desc"} onSort={() => onOrder(by)} align={align}>{text}</SortHead> : text;
  };
  return (
    <tr>
      <th scope="col" className={`${th} ${PINNED_LEFT} ${z} text-left`}>Participant</th>
      {cols.map((c) => <th scope="col" key={c.id} className={`${th} text-center ${c.kind === "development" ? "border-l border-line" : ""}`}>{label(c.id, c.label)}</th>)}
      {SUMMARY_COLS.map((h) =>
        <th scope="col" key={h} className={`${th} text-right ${h === "Whole yrs" ? "border-l border-line" : ""} ${STUCK[h] ? `${STUCK[h]} ${z}` : ""}`}>{label(h, h, "right")}</th>)}
    </tr>
  );
}

/** A line's rows under its header: the line, whether it is closed, how many candidates took part and how many research
 *  trials they came from, the earlier searches of its holdout, its targets and its development period, then the column
 *  labels over the line's participant rows (the first line reads under the sticky table header). */
function LineRows({ line, first, cols, metric, order, onOrder, all, only, shortDays, summary, picked }: {
  line: HistoryLine; first: boolean; cols: Column[]; metric: Metric; order: Order; onOrder: (o: Order) => void; all: boolean; only: Causes; shortDays: number;
  summary: string | null | undefined; picked: Picked;
}) {
  // A Cause shows its rows whatever their edge, so the no-edge filter applies only to All.
  const rows = ordered(line.rows, order), edgeless = (r: HistoryRow) => !all && only === "all" && noEdge(r), other = (r: HistoryRow) => only !== "all" && cause(r) !== only;
  const shown = rows.filter((r) => !edgeless(r) && !other(r)), hidden = { edge: rows.filter(edgeless).length, cause: rows.filter(other).length };
  return (
    <tbody className="border-t border-line">
      <LineHeader line={line} colSpan={cols.length + 11} hidden={hidden} />
      {summary && <LineSummary text={summary} colSpan={cols.length + 11} />}
      {!first && <ColumnHeads cols={cols} pinned={false} metric={metric} order={order} onOrder={onOrder} />}
      {shown.map((row) => (
        <tr key={row.run} className="hover:bg-row-hover">
          <th className={`${PINNED_LEFT} z-10 max-w-56 truncate text-left font-mono font-normal`}>
            <Tip content={<div className="space-y-0.5"><p>Research run {row.run} · source {row.source_sha256.slice(0, 12)}</p><p>{CAUSES_SAID[cause(row)][1]}</p></div>}>
              <span>{row.candidate ?? row.source_sha256.slice(0, 12)}</span></Tip>
          </th>
          {cols.map((c) => <Cell key={c.id} cell={cellAt(row, c)} row={row} column={c} line={line} metric={metric} shortDays={shortDays} picked={picked} />)}
          <Summary row={row} line={line} />
        </tr>
      ))}
    </tbody>
  );
}

/** The line-close history heatmap (docs/plans/line-close-history-test-20261110.zh.md 4): every closed or closing line's
 *  participants against shared veto-year columns (YYYY-MM: four quarters counted back from a period's start), the
 *  development period, the holdout and the forward part, each cell a separate replay from flat; the verdicts and the
 *  participant-deflated Sharpe as `research history` gives them. A falsification test, not out-of-sample validation. */
export function HistoryPage() {
  const { history, reading, error, next } = useHistory();
  const [metric, setMetric] = useState<Metric>("annual_return"), [order, setOrder] = useState<Order>("development"), [all, setAll] = useState(false);
  const [only, setOnly] = useState<Causes>("all");
  const lines = history?.lines ?? [], cols = useMemo(() => columns(lines), [lines]);
  const summaries = useResearchLines().lines, picked = usePicked(lines);
  if (!history && error) return <Empty title="Can't read the history tests" next={<NextSteps steps={next} className="mt-3 text-left" />}>{error}</Empty>;
  if (history && !lines.length) return <Empty title="No line has a history test yet">A line's closing replays every participant over the years before its development period, its holdout and what follows; they show here as they run.</Empty>;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex min-h-(--header-h) shrink-0 flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1 text-dense">
        <span className="whitespace-nowrap font-semibold">Line-close history</span>
        <span className="whitespace-normal text-fg-faint">{history ? <>{plural(lines.length, "line")} · each cell replayed from flat{reading ? " · reading…" : ""}{error ? ` · ${error}` : ""}</> : <Skeleton className="w-40" />}</span>
        <PickedBar lines={lines} picked={picked} />
        <span className="ml-auto flex shrink-0 items-center gap-3">
          <DropdownChoice<Causes> name="Cause" label="Cause" options={CAUSES} value={only} onChange={setOnly} />
          <Tip content={only === "all" ? null : "A Cause shows its rows whatever their edge"}>
            <label className={`flex items-center gap-1.5 whitespace-nowrap ${only === "all" ? "text-fg-muted" : "text-fg-ghost"}`}>
              <input type="checkbox" checked={all} disabled={only !== "all"} onChange={(e) => setAll(e.target.checked)} />Rows with no edge</label></Tip>
          <DropdownChoice<Metric> name="Show" label="Show" options={METRICS} value={metric} onChange={setMetric} />
          <DropdownChoice<Order> name="Order" label="Order" options={ORDERS} value={order} onChange={setOrder} />
          <InfoTip label="How to read it" text={`Colour: ${colourWords(metric)} · warning mark: a drawdown surprise${history ? ` · grey: under ${history.short_days} days, not counted (a whole veto year still joins both rules)` : ""} · muted: a holdout cut short by the market, not counted · hatched: part of a year. `
            + "The test only falsifies: a candidate is falsified when the 95% upper bound of the Sharpe ratio pooled over the whole veto years and the holdout is below zero (Sharpe UB), or when a segment draws down deeper than 99% of same-length paths drawn from its development run (DD surprise). "
            + "False alarm: how often the Sharpe rule would falsify a strategy with a true annual Sharpe ratio of 1 over these days (lower is better; at a true ratio of 0 it is 5%, the rule's size). It tests, it does not validate, and picking by it is a choice among the participants."
            + (history ? ` ${history.falsification.limitation}` : "")} />
        </span>
      </div>
      <div className="@container min-h-0 flex-1 overflow-auto">
        <table className="border-separate border-spacing-0 text-dense">
          <thead className="sticky top-0 z-20 bg-island"><ColumnHeads cols={cols} pinned metric={metric} order={order} onOrder={setOrder} /></thead>
          {history ? lines.map((l, i) => <LineRows key={l.line} line={l} first={i === 0} cols={cols} metric={metric} order={order} onOrder={setOrder} all={all} only={only}
                                                          shortDays={history.short_days} summary={summaries.find((s) => s.name === l.line)?.summary} picked={picked} />) : (
            <tbody className="border-t border-line">
              {[0, 1, 2, 3, 4].map((r) => (
                <tr key={r}>
                  <th className={`${PINNED_LEFT} z-10 py-1 text-left font-normal`}><Skeleton className="w-32" /></th>
                  {cols.map((c) => <td key={c.id} className="p-0.5"><div className="skeleton h-7 min-w-[4.75rem] rounded-badge opacity-45" /></td>)}
                  {SUMMARY_COLS.map((h) => <td key={h} className={`px-2 text-right ${STUCK[h] ?? ""}`}><Skeleton className="w-8" /></td>)}
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </div>
    </div>
  );
}
