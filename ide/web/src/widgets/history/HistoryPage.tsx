import { memo, useCallback, useDeferredValue, useMemo, useState, type ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { cause, CAUSES_SAID, colourWords, noEdge, ordered, type Cause, type Metric, type Order } from "../../model/history";
import { commonPrefix, leading, groups, openingLine, pageSlots, pageTexts, slotted, type Slots } from "../../model/historyLine";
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
import { NARROW_AT, Pane, useNarrow, usePaneWidth } from "./narrow";
import { PickedBar, usePicked, type Picked } from "./LinePanels";
import { HeadColumns, LineRow, listColumns } from "./LineRow";
import { LoadingLine } from "./LoadingLines";
import { TextButton } from "../../ui/TextButton";

const METRICS = [{ value: "annual_return", label: "Annual return" }, { value: "mark_max_drawdown", label: "Max drawdown" },
                 { value: "sharpe_365", label: "Sharpe" }] as const;
const ORDERS = [{ value: "verdict", label: "Verdict, holdout DSR" }, { value: "development", label: "Development Sharpe" }, { value: "median", label: "Median whole-year return" },
                { value: "holdout_return", label: "Holdout annual return" },
                { value: "holdout_sharpe", label: "Holdout Sharpe" }, { value: "holdout_drawdown", label: "Holdout max drawdown" }] as const;
type Causes = Cause | "all";
const CAUSES = [{ value: "all", label: "All" }, ...(Object.keys(CAUSES_SAID) as Cause[]).map((value) => ({ value, label: CAUSES_SAID[value][0] }))] as const;

/** The box the lines sit in: its question over what it counts, `actions` at its right end, then the column heads and
 *  the lines on one grid as wide as a line's table fills, never narrower than its columns' content. */
function Box({ note, actions, children }: { note: ReactNode; actions?: ReactNode; children: ReactNode }) {
  const narrow = useNarrow(), paneWidth = usePaneWidth();
  return (
    <section className="w-max min-w-full rounded-card border border-card-border bg-island">
      <div className="sticky left-0 flex h-12 w-[calc(100cqw-18px)] items-center gap-3 px-4">
        <h3 className="text-ui font-semibold whitespace-nowrap">Does any participant pass the closing rule?</h3>
        <span className="min-w-0 flex-1 truncate text-fg-faint">{note}</span>
        {actions}
      </div>
      <div className="grid min-w-min" style={{ gridTemplateColumns: listColumns(narrow), width: paneWidth + 32 }}>
        <HeadColumns />
        {children}
      </div>
    </section>
  );
}

type Shown = { lines: readonly HistoryLine[]; slots: Slots; metric: Metric; order: Order; off: (r: HistoryRow) => boolean; shortDays: number; picked: Picked };

/** Every line as an accordion in one box, "Does any participant pass the closing rule?": the column heads, then a head row
 *  per line, the first line open; a click on a head row opens or closes its line, and the box's bar opens or closes all, each
 *  greyed while it has nothing to do. Many lines take long to draw open, so the bar answers a click first and the rows follow. */
function Lines(p: Shown) {
  const { lines, off } = p, [opened, setOpened] = useState<ReadonlySet<string> | null>(null);
  const first = openingLine(lines, (l) => leading(l, l.rows.filter((r) => !off(r))))?.line, open = openLines(opened, first);
  const set = useCallback((name: string, on: boolean) => setOpened((now) => { const next = new Set(openLines(now, first)); if (on) next.add(name); else next.delete(name); return next; }), [first]);
  const all = (label: string, idle: boolean, run: () => void) => <TextButton aria-disabled={idle || undefined} onClick={idle ? undefined : run}>{label}</TextButton>;
  return (
    <Box note={`${plural(lines.length, "line")} · each segment replayed from flat`} actions={<>
      {all("Expand all", lines.every((l) => open.has(l.line)), () => setOpened(new Set(lines.map((l) => l.line))))}
      {all("Collapse all", !lines.some((l) => open.has(l.line)), () => setOpened(new Set()))}</>}>
      <Rows {...p} opened={useDeferredValue(opened)} first={first} set={set} />
    </Box>
  );
}

/** The open lines: those the user left open, before that the first. */
const openLines = (opened: ReadonlySet<string> | null, first: string | undefined): ReadonlySet<string> => opened ?? new Set(first === undefined ? [] : [first]);

const Rows = memo(function Rows({ lines, slots, metric, order, off, shortDays, picked, opened, first, set }: Shown & { opened: ReadonlySet<string> | null; first: string | undefined; set: (name: string, on: boolean) => void }) {
  const texts = useMemo(() => pageTexts(lines), [lines]), summaries = useResearchLines().lines, shownOpen = openLines(opened, first);
  return lines.map((line) => {
    const rows = ordered(line.rows, order), shown = rows.filter((r) => !off(r)), open = shownOpen.has(line.line);
    return <LineRow key={line.line} line={line} cols={slotted(line, slots)} texts={texts} near={leading(line, shown)} prefix={commonPrefix(line.rows.map((r) => r.candidate))}
                    groups={groups(shown)} metric={metric} shortDays={shortDays} picked={picked} hidden={verdictCounts({ ...line, rows: line.rows.filter(off) })}
                    summary={summaries.find((s) => s.name === line.line)?.summary} open={open} toggle={() => set(line.line, !open)} />;
  });
});

/** The page's scroll pane, its size told to what it holds; a component of its own, so that a page that first showed why
 *  the history cannot be read measures the pane once it draws it. */
function Scroller({ children }: { children: ReactNode }) {
  const [pane, size] = useSize();
  return (
    <div ref={pane} className="@container relative min-h-0 flex-1 overflow-auto">
      <Pane value={{ narrow: size.width > 0 && size.width < NARROW_AT, width: Math.max(0, size.width - 50) }}><div className="w-max min-w-full p-2 pb-6">{children}</div></Pane>
    </div>
  );
}

/** The line-close history page (docs/plans/line-close-history-test-20261110.zh.md 4): first whether any participant
 *  of each closed or closing line passes the closing rule, then one section per line, its participants grouped by verdict
 *  against the line's own segment columns, each a separate replay from flat; the verdicts and the participant-deflated
 *  Sharpe as `research history` gives them. A falsification test, not out-of-sample validation. */
export function HistoryPage() {
  const { history, reading, error, next } = useHistory();
  const [metric, setMetric] = useState<Metric>("annual_return"), [order, setOrder] = useState<Order>("verdict"), [all, setAll] = useState(false);
  const [only, setOnly] = useState<Causes>("all");
  // A Cause shows its rows whatever their edge, so the no-edge filter applies only to All.
  const off = (r: HistoryRow) => (!all && only === "all" && noEdge(r)) || (only !== "all" && cause(r) !== only);
  const lines = history?.lines ?? [], slots = useMemo(() => pageSlots(lines), [lines]), picked = usePicked(lines);
  if (!history && error) return <Empty title="Can't read the history tests" next={<NextSteps steps={next} className="mt-3 text-left" />}>{error}</Empty>;
  if (history && !lines.length) return <Empty title="No line has a history test yet">A line's closing replays every participant over the years before its development period, its holdout and what follows; they show here as they run.</Empty>;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex min-h-(--header-h) shrink-0 flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1 text-dense">
        <span className="whitespace-nowrap font-semibold">Line-close history</span>
        <span className="min-w-0 flex-1 truncate text-fg-faint">{history ? <>{plural(lines.length, "line")} · each cell replayed from flat · ledger {history.ledger_commit.slice(0, 8)}{reading ? " · reading…" : ""}{error ? ` · ${error}` : ""}</> : <Skeleton className="w-40" />}</span>
        <PickedBar lines={lines} picked={picked} />
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <DropdownChoice<Causes> name="Cause" label="Cause" options={CAUSES} value={only} onChange={setOnly} />
          <Tip content={only === "all" ? null : "A Cause shows its rows whatever their edge"}>
            <label className={`flex items-center gap-1.5 whitespace-nowrap ${only === "all" ? "text-fg-muted" : "text-fg-ghost"}`}>
              <input type="checkbox" checked={all} disabled={only !== "all"} onChange={(e) => setAll(e.target.checked)} />Rows with no edge</label></Tip>
          <DropdownChoice<Metric> name="Tiles show" label="Tiles show" options={METRICS} value={metric} onChange={setMetric} />
          <DropdownChoice<Order> name="Order" label="Order" options={ORDERS} value={order} onChange={setOrder} />
          <InfoTip label="How to read it" text={`Each tile: annual return over max drawdown (DD) · colour: ${colourWords(metric)} · star: a segment a verdict reads (a whole veto year, the holdout) that passes its gate${history ? ` · grey: under ${history.short_days} days, not counted (a whole veto year: judged on nothing)` : ""} · muted: a holdout cut short by the market, not counted · hatched: part of a year. `
            + "Gates: the development run's deflated Sharpe at least 0.50, every whole veto year's annual return at least 0, the holdout's deflated Sharpe with prior trials at least 0.50; a tick and pass in green, a cross and fail in amber, a deflated Sharpe that cannot be computed undecided. An account whose equity reached zero loses its veto year and passes no holdout; returns, drawdowns and worst days are otherwise readings only. By segment: the leading participant's return in each segment, a point per segment. Replays: valid, invalid (red), not run yet, the counts in the tip. "
            + "Rows run by verdict, passes, fails, then undecided; the leading one is the first by verdict, then by its holdout deflated Sharpe. A line opened before the rule is a re-read that decides nothing. The verdict reads the development run, the veto years and the holdout apart; it tests, it does not validate, and picking by it is a choice among the participants."} />
        </span>
      </div>
      <Scroller>
        {history ? <Lines lines={lines} slots={slots} metric={metric} order={order} off={off} shortDays={history.short_days} picked={picked} />
          : <div role="status" aria-label="Reading the history tests"><div inert><Box note={<Skeleton className="w-64" />}><LoadingLine /></Box></div></div>}
      </Scroller>
    </div>
  );
}
