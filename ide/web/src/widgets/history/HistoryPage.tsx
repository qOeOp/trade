import { useMemo, useState } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { cause, CAUSES_SAID, colourWords, noEdge, ordered, type Cause, type Metric, type Order } from "../../model/history";
import { closest, commonPrefix, groups, pageSlots, slotted, type Slots } from "../../model/historyLine";
import { verdictCounts } from "../../model/historyReading";
import { useHistory } from "../../state/history";
import { useResearchLines } from "../../state/researchLines";
import { DropdownChoice } from "../../ui/Dropdown";
import { InfoTip } from "../../ui/InfoTip";
import { Skeleton } from "../../ui/Missing";
import { NextSteps } from "../../ui/NextSteps";
import { Tip } from "../../ui/Tip";
import { Empty } from "../../ui/Waiting";
import { useSize } from "../../ui/hooks/useSize";
import { NARROW_AT, Pane } from "./narrow";
import { LineHeader } from "./LineHeader";
import { LineSummary, PickedBar, usePicked, type Picked } from "./LinePanels";
import { LineTable } from "./LineTable";
import { Overview, sectionId } from "./Overview";

const METRICS = [{ value: "annual_return", label: "Annual return" }, { value: "mark_max_drawdown", label: "Max drawdown" },
                 { value: "sharpe_365", label: "Sharpe" }] as const;
const ORDERS = [{ value: "closest", label: "Closest to targets" }, { value: "development", label: "Development Sharpe" }, { value: "median", label: "Median whole-year return" },
                { value: "meeting", label: "Years meeting targets" }, { value: "holdout_return", label: "Holdout annual return" },
                { value: "holdout_sharpe", label: "Holdout Sharpe" }, { value: "holdout_drawdown", label: "Holdout max drawdown" }] as const;
type Causes = Cause | "all";
const CAUSES = [{ value: "all", label: "All" }, ...(Object.keys(CAUSES_SAID) as Cause[]).map((value) => ({ value, label: CAUSES_SAID[value][0] }))] as const;

/** One line's section: its header on the table's column grid, then its table, then its closing summary folded. */
function LineSection({ line, slots, metric, order, off, shortDays, summary, picked }: {
  line: HistoryLine; slots: Slots; metric: Metric; order: Order; off: (r: HistoryRow) => boolean; shortDays: number; summary: string | null | undefined; picked: Picked;
}) {
  const rows = ordered(line.rows, order, line.targets), cols = slotted(line, slots), prefix = commonPrefix(line.rows.map((r) => r.candidate));
  const near = closest(line, line.rows.filter((r) => !off(r))), hidden = verdictCounts({ ...line, rows: line.rows.filter(off) });
  return (
    <section id={sectionId(line.line)} className="mt-6 w-max scroll-mt-3 rounded-card border border-card-border first:mt-0">
      <LineHeader line={line} cols={cols} near={near} prefix={prefix} />
      <LineTable line={line} cols={cols} groups={groups(rows.filter((r) => !off(r)))} prefix={prefix} near={near} metric={metric}
                 shortDays={shortDays} picked={picked} hidden={hidden} />
      {summary && <LineSummary text={summary} />}
    </section>
  );
}

/** The line-close history page (docs/plans/line-close-history-test-20261110.zh.md 4): first whether any participant
 *  of each closed or closing line meets the targets, then one section per line, its participants grouped by verdict
 *  against the line's own segment columns, each a separate replay from flat; the verdicts and the participant-deflated
 *  Sharpe as `research history` gives them. A falsification test, not out-of-sample validation. */
export function HistoryPage() {
  const { history, reading, error, next } = useHistory();
  const [metric, setMetric] = useState<Metric>("annual_return"), [order, setOrder] = useState<Order>("closest"), [all, setAll] = useState(false);
  const [only, setOnly] = useState<Causes>("all");
  // A Cause shows its rows whatever their edge, so the no-edge filter applies only to All.
  const off = (r: HistoryRow) => (!all && only === "all" && noEdge(r)) || (only !== "all" && cause(r) !== only);
  const [pane, size] = useSize();
  const lines = history?.lines ?? [], slots = useMemo(() => pageSlots(lines), [lines]), summaries = useResearchLines().lines, picked = usePicked(lines);
  if (!history && error) return <Empty title="Can't read the history tests" next={<NextSteps steps={next} className="mt-3 text-left" />}>{error}</Empty>;
  if (history && !lines.length) return <Empty title="No line has a history test yet">A line's closing replays every participant over the years before its development period, its holdout and what follows; they show here as they run.</Empty>;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex min-h-(--header-h) shrink-0 items-center gap-3 overflow-hidden px-3 py-1 text-dense">
        <span className="whitespace-nowrap font-semibold">Line-close history</span>
        <span className="min-w-0 flex-1 truncate text-fg-faint">{history ? <>{plural(lines.length, "line")} · each cell replayed from flat · ledger {history.ledger_commit.slice(0, 8)}{reading ? " · reading…" : ""}{error ? ` · ${error}` : ""}</> : <Skeleton className="w-40" />}</span>
        <PickedBar lines={lines} picked={picked} />
        <span className="flex shrink-0 items-center gap-3">
          <DropdownChoice<Causes> name="Cause" label="Cause" options={CAUSES} value={only} onChange={setOnly} />
          <Tip content={only === "all" ? null : "A Cause shows its rows whatever their edge"}>
            <label className={`flex items-center gap-1.5 whitespace-nowrap ${only === "all" ? "text-fg-muted" : "text-fg-ghost"}`}>
              <input type="checkbox" checked={all} disabled={only !== "all"} onChange={(e) => setAll(e.target.checked)} />Rows with no edge</label></Tip>
          <DropdownChoice<Metric> name="Tiles show" label="Tiles show" options={METRICS} value={metric} onChange={setMetric} />
          <DropdownChoice<Order> name="Order" label="Order" options={ORDERS} value={order} onChange={setOrder} />
          <InfoTip label="How to read it" text={`Each tile: annual return over max drawdown (DD) · colour: ${colourWords(metric)} · star: a segment a verdict reads (a whole veto year, the holdout) that meets both targets${history ? ` · grey: under ${history.short_days} days, not counted (a whole veto year: drawdown alone)` : ""} · muted: a holdout cut short by the market, not counted · hatched: part of a year. `
            + "Rows group by verdict; the closest is the first by verdict, then by its gap to the targets. The verdict reads the veto years and the holdout apart; it tests, it does not validate, and picking by it is a choice among the participants."} />
        </span>
      </div>
      <div ref={pane} className="@container min-h-0 flex-1 overflow-auto">
        {history ? <Pane value={{ narrow: size.width > 0 && size.width < NARROW_AT, width: Math.max(0, size.width - 26) }}><div className="w-max min-w-full pb-6">
          <Overview lines={lines} shortDays={history.short_days} off={off} />
          <div className="px-3">
            {lines.map((l) => <LineSection key={l.line} line={l} slots={slots} metric={metric} order={order} off={off} shortDays={history.short_days}
                                           summary={summaries.find((s) => s.name === l.line)?.summary} picked={picked} />)}
          </div>
        </div></Pane> : <div className="space-y-2 p-3">{[0, 1, 2, 3, 4].map((r) => <Skeleton key={r} className="h-6 w-96" />)}</div>}
      </div>
    </div>
  );
}
