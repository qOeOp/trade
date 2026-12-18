import type { ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import type { Metric } from "../../model/history";
import { groupNote, hiddenWords, invalidAt, pctTarget, shortName, widths, type Column, type Group } from "../../model/historyLine";
import { tileWord } from "../../model/historyReading";
import { Tip } from "../../ui/Tip";
import type { Picked } from "./LinePanels";
import { Badge } from "./LineTips";
import { useNarrow, usePaneWidth } from "./narrow";
import { HoldoutCells, NameCell, OPENS, VerdictCell, VetoCells, ZONE, ZONE_HEAD } from "./RowCells";
import { SegmentCell } from "./SegmentCell";

/** A head cell of the second row: its label, a tip with what it means when the label alone does not say. */
const Sub = ({ children, tip, className = "" }: { children: ReactNode; tip?: ReactNode; className?: string }) => (
  <th scope="col" className={`h-8 overflow-hidden border-b border-line-strong px-2 font-medium whitespace-nowrap text-fg-muted ${className}`}>
    <Tip content={tip}><span className={`block truncate ${tip ? "underline decoration-fg-ghost decoration-dotted underline-offset-4" : ""}`}>{children}</span></Tip></th>
);
/** A zone's head in the first row: the group's name in bold, its targets small after it. */
const Band = ({ span, zone, opens, children, note }: { span: number; zone: string; opens: boolean; children: ReactNode; note?: ReactNode }) => (
  <th scope="colgroup" colSpan={span} className={`h-8 truncate border-t border-line-strong px-2 text-left font-bold whitespace-nowrap text-fg ${zone} ${opens ? OPENS : ""}`}>
    {children}{note && <span className="ml-2 text-small font-normal text-fg-faint">{note}</span>}</th>
);

const VERDICT = (v: boolean | null): readonly [string, string] => (v === true ? ["Meets", "text-meets-fg"] : v === false ? ["Misses", "text-misses-fg"] : ["Undecided", "text-fg-muted"]);
/** A group's caption in a short phrase; its tip has the detail (model/historyLine's groupNote). */
const PHRASE: Record<string, string> = { true: "meet both targets", false: "short of a target", null: "waiting on a reading" };
/** A segment column's head label, short enough for its slot; the tip has its whole name and dates. */
const slotLabel = (c: Column) => (c.kind === "development" ? "Dev" : c.label);

/** A row spanning the participant zone, the other zones' tints kept under it so each zone runs unbroken to the last row. */
function Spanning({ cols, children, className = "" }: { cols: number; children: ReactNode; className?: string }) {
  return (
    <tr className={className}>
      <td colSpan={2} className="overflow-hidden pr-2 whitespace-nowrap">{children}</td>
      <td colSpan={3} className={`${ZONE.veto} ${OPENS}`} /><td colSpan={3} className={`${ZONE.holdout} ${OPENS}`} />
      <td colSpan={cols} className={OPENS} />
    </tr>
  );
}

/** One line's participants against its own columns, `table-layout: fixed`, in zones: the participant and its verdict,
 *  the veto years, the holdout, then each segment replayed from flat. A two-row head names each zone with its targets
 *  over its columns; rows group by verdict, each group with what it means, and under the last how many rows the page's
 *  filters hide, by verdict. */
export function LineTable({ line, cols, groups, prefix, near, metric, shortDays, picked, hidden }: {
  line: HistoryLine; cols: readonly Column[]; groups: readonly Group[]; prefix: string; near: HistoryRow | null; metric: Metric; shortDays: number;
  picked: Picked; hidden: { meets: number; misses: number; undecided: number };
}) {
  const narrow = useNarrow(), t = line.targets, w = widths(cols, narrow, usePaneWidth()), d = line.discount;
  const targets = t ? `≥ ${pctTarget(t.annual_return)} · DD ≤ ${pctTarget(t.max_drawdown)}` : "no targets set";
  return (
    <table className="table-fixed border-separate border-spacing-0 text-dense tabular-nums" style={{ width: w.reduce((a, b) => a + b, 0) }}>
      <colgroup>{w.map((x, i) => <col key={i} style={{ width: x }} />)}</colgroup>
      <thead>
        <tr>
          <Band span={2} zone={ZONE_HEAD.participant} opens={false}>Participant</Band>
          <Band span={3} zone={ZONE_HEAD.veto} opens note={targets}>Veto years</Band>
          <Band span={3} zone={ZONE_HEAD.holdout} opens note={targets}>Holdout</Band>
          <Band span={cols.length} zone={ZONE_HEAD.segments} opens note={metric === "sharpe_365" ? "Sharpe over return" : "return over DD"}>Segments</Band>
        </tr>
        <tr>
          <Sub className={`${ZONE_HEAD.participant} text-left`} tip={prefix ? `Names without the line's prefix ${prefix}` : null}>{prefix ? `${prefix}…` : "Name"}</Sub>
          <Sub className={`${ZONE_HEAD.participant} text-left`} tip="Both targets, on the veto years and the holdout">Verdict</Sub>
          <Sub className={`${ZONE_HEAD.veto} ${OPENS} text-right`} tip="The whole veto years' median annual return">Median</Sub>
          <Sub className={`${ZONE_HEAD.veto} text-right`} tip="The veto years' worst mark drawdown">Worst DD</Sub>
          <Sub className={`${ZONE_HEAD.veto} text-right`} tip="Whole years · profitable · meeting both targets, then the worst whole year's annual return">Yrs · worst</Sub>
          <Sub className={`${ZONE_HEAD.holdout} ${OPENS} text-right`}>Return</Sub>
          <Sub className={`${ZONE_HEAD.holdout} text-right`}>DD</Sub>
          <Sub className={`${ZONE_HEAD.holdout} text-right`} tip={`The holdout's deflated Sharpe over ${d ? `${d.trials} participants (${d.trials_with_prior ?? "–"} with the earlier holdout searches, in each value's tip)` : "the participants"}`}>DSR</Sub>
          {cols.map((c, i) => {
            const x = c.kind === "holdout_year" || c.none ? null : invalidAt(line, c);
            const tip = c.none ? "No such segment on this line" : <div className="space-y-0.5"><p className="font-semibold">{c.kind === "development" ? "Development period" : c.label} · {c.sub}</p>
              {x && x.count > 0 && <p className="text-fail-fg">{plural(x.count, "invalid run")}: {x.causes.map(([k, n]) => `${tileWord(k)} ${n}`).join(" · ")}</p>}</div>;
            return (
              <th key={c.id} scope="col" className={`h-8 overflow-hidden border-b border-line-strong px-0.5 font-medium whitespace-nowrap text-fg-muted ${ZONE_HEAD.segments} ${i === 0 ? OPENS : ""}`}>
                <Tip content={tip}><span className="flex items-center justify-center gap-1"><span className={`truncate ${c.none ? "text-fg-ghost" : ""}`}>{slotLabel(c)}</span>
                  {x && x.count > 0 && <Badge fail>{x.count}</Badge>}</span></Tip></th>
            );
          })}
        </tr>
      </thead>
      <tbody>
        {groups.map((g) => {
          const [word, tone] = VERDICT(g.verdict);
          return [
            <Spanning key={`g${g.verdict}`} cols={cols.length} className="h-7 *:border-b *:border-line">
              <Tip content={groupNote(g)}><span className="block truncate"><span className={`font-semibold ${tone}`}>{word}</span>
                <span className="ml-1.5 text-fg-muted">{g.rows.length}</span><span className="ml-3 text-small text-fg-faint">{PHRASE[String(g.verdict)]}</span></span></Tip>
            </Spanning>,
            ...g.rows.map((r) => (
              <tr key={r.run} className="h-11 *:border-b *:border-line hover:bg-row-hover">
                <NameCell row={r} name={shortName(r, prefix)} near={r === near} />
                <VerdictCell row={r} line={line} />
                <VetoCells row={r} line={line} />
                <HoldoutCells row={r} line={line} />
                {cols.map((c, i) => <SegmentCell key={c.id} row={r} column={c} line={line} metric={metric} shortDays={shortDays} picked={picked} first={i === 0} />)}
              </tr>
            )),
          ];
        })}
        {hiddenWords(hidden) && <Spanning cols={cols.length} className="h-7"><span className="text-small text-fg-faint">{hiddenWords(hidden)}</span></Spanning>}
      </tbody>
    </table>
  );
}
