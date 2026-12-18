import type { ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import type { Metric } from "../../model/history";
import { invalidAt, pctTarget, shortName, widths, type Column, type Group } from "../../model/historyLine";
import { tileWord } from "../../model/historyReading";
import { Tip } from "../../ui/Tip";
import type { Picked } from "./LinePanels";
import { Badge } from "./LineTips";
import { useNarrow, usePaneWidth } from "./narrow";
import { HoldoutCells, NameCell, OPENS, VerdictCell, VetoCells, ZONE_HEAD } from "./RowCells";
import { SegmentCell } from "./SegmentCell";

/** A head cell: its label, a tip with what it means when the label alone does not say, and after it small notes. */
const Head = ({ span = 1, zone, opens, bold = false, tip, note, children }: { span?: number; zone: string; opens: boolean; bold?: boolean; tip?: ReactNode; note?: ReactNode; children: ReactNode }) => (
  <th scope={span > 1 ? "colgroup" : "col"} colSpan={span} className={`h-8 overflow-hidden border-y border-line-strong px-2 text-left whitespace-nowrap ${bold ? "font-bold text-fg" : "font-medium text-fg-muted"} ${zone} ${opens ? OPENS : ""}`}>
    <Tip content={tip}><span className="block truncate"><span className={tip ? "underline decoration-fg-ghost decoration-dotted underline-offset-4" : ""}>{children}</span>
      {note && <span className="ml-2 text-small font-normal text-fg-faint">{note}</span>}</span></Tip></th>
);

/** A segment column's head label, short enough for its slot; the tip has its whole name and dates. */
const slotLabel = (c: Column) => (c.kind === "development" ? "Dev" : c.label);

/** One line's participants against its own columns, `table-layout: fixed`, in zones: the participant and its verdict,
 *  the veto years, the holdout, then each segment replayed from flat. One head row names each zone with its targets;
 *  each reading carries its own key; the rows run in their verdict groups' order, meets, misses, then undecided, with no
 *  row between groups, as the verdict column says which each is in. */
export function LineTable({ line, cols, groups, prefix, near, metric, shortDays, picked }: {
  line: HistoryLine; cols: readonly Column[]; groups: readonly Group[]; prefix: string; near: HistoryRow | null; metric: Metric; shortDays: number;
  picked: Picked;
}) {
  const narrow = useNarrow(), t = line.targets, w = widths(cols, narrow, usePaneWidth()), d = line.discount;
  const targets = t ? `≥ ${pctTarget(t.annual_return)} · ≤ ${pctTarget(t.max_drawdown)}` : "no targets set";
  return (
    <table className="table-fixed border-separate border-spacing-0 text-dense tabular-nums" style={{ width: w.reduce((a, b) => a + b, 0) }}>
      <colgroup>{w.map((x, i) => <col key={i} style={{ width: x }} />)}</colgroup>
      <thead>
        <tr>
          <Head zone={ZONE_HEAD.participant} opens={false} tip={prefix ? `Names without the line's prefix ${prefix}` : null}>Participant</Head>
          <Head zone={ZONE_HEAD.participant} opens={false} tip="Both targets, on the veto years and the holdout">Verdict</Head>
          <Head span={3} zone={ZONE_HEAD.veto} opens bold note={targets} tip="The whole veto years' median annual return and worst mark drawdown against the targets, then whole years · profitable · meeting both targets and the worst whole year's annual return">Veto years</Head>
          <Head span={3} zone={ZONE_HEAD.holdout} opens bold note={targets} tip={`The holdout's annual return and mark drawdown against the targets, then its deflated Sharpe over ${d ? `${d.trials} participants (${d.trials_with_prior ?? "–"} with the earlier holdout searches, in each value's tip)` : "the participants"}`}>Holdout</Head>
          {cols.map((c, i) => {
            const x = c.kind === "holdout_year" || c.none ? null : invalidAt(line, c);
            const tip = c.none ? "No such segment on this line" : <div className="space-y-0.5"><p className="font-semibold">{c.kind === "development" ? "Development period" : c.label} · {c.sub}</p>
              <p className="text-fg-faint">Each tile: {metric === "sharpe_365" ? "Sharpe over return" : "return over DD"}</p>
              {x && x.count > 0 && <p className="text-fail-fg">{plural(x.count, "invalid run")}: {x.causes.map(([k, n]) => `${tileWord(k)} ${n}`).join(" · ")}</p>}</div>;
            return (
              <th key={c.id} scope="col" className={`h-8 overflow-hidden border-y border-line-strong px-0.5 font-medium whitespace-nowrap text-fg-muted ${ZONE_HEAD.segments} ${i === 0 ? OPENS : ""}`}>
                <Tip content={tip}><span className="flex items-center justify-center gap-1"><span className={`truncate ${c.none ? "text-fg-ghost" : ""}`}>{slotLabel(c)}</span>
                  {x && x.count > 0 && <Badge fail>{x.count}</Badge>}</span></Tip></th>
            );
          })}
        </tr>
      </thead>
      <tbody>
        {groups.flatMap((g) => g.rows).map((r) => (
          <tr key={r.run} className="h-11 *:border-b *:border-line hover:bg-row-hover">
            <NameCell row={r} name={shortName(r, prefix)} near={r === near} />
            <VerdictCell row={r} line={line} />
            <VetoCells row={r} line={line} />
            <HoldoutCells row={r} line={line} />
            {cols.map((c, i) => <SegmentCell key={c.id} row={r} column={c} line={line} metric={metric} shortDays={shortDays} picked={picked} first={i === 0} />)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
