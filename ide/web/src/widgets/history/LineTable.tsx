import type { ReactNode } from "react";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import type { Metric } from "../../model/history";
import { groupNote, hiddenWords, pctTarget, shortName, widths, type Column, type Group } from "../../model/historyLine";
import type { Picked } from "./LinePanels";
import { useNarrow, usePaneWidth } from "./narrow";
import { DsrCell, HoldoutMeters, NameCell, PIN_NAME, pinVerdict, VerdictCell, VetoMeters, YearsCell } from "./RowCells";
import { SegmentCell } from "./SegmentCell";

const TH = "bg-island-alt font-normal whitespace-nowrap";
/** A column head: its label, then its sub-label small and faint on one line or, given as a pair, on two, each
 *  clipped to the column. */
const Head = ({ label, sub, className = "" }: { label: ReactNode; sub: string | readonly [string, string]; className?: string }) => (
  <th scope="col" className={`${TH} sticky top-7 z-20 overflow-hidden border-b border-card-border pt-0.5 pb-1.5 align-top text-fg-muted ${className || "px-3 text-left"}`}>
    <span className="block truncate">{label}</span>
    {(typeof sub === "string" ? [sub] : sub).map((s) => <span key={s} className="block truncate text-small text-fg-faint">{s}</span>)}
  </th>
);

const VERDICT = (v: boolean | null): readonly [string, string] => (v === true ? ["Meets", "text-meets-fg"] : v === false ? ["Misses", "text-misses-fg"] : ["Undecided", "text-fg-muted"]);

/** One line's participants against its own columns, `table-layout: fixed`: the participant and verdict pinned at the
 *  left, the readings against the targets, then each segment replayed from flat; rows grouped by verdict, each group
 *  with what it means; under the last, how many rows the page's filters hide, by verdict, so it shows also when a
 *  whole group is hidden. */
export function LineTable({ line, cols, groups, prefix, near, metric, shortDays, picked, hidden }: {
  line: HistoryLine; cols: readonly Column[]; groups: readonly Group[]; prefix: string; near: HistoryRow | null; metric: Metric; shortDays: number;
  picked: Picked; hidden: { meets: number; misses: number; undecided: number };
}) {
  const narrow = useNarrow(), t = line.targets, w = widths(cols, narrow, usePaneWidth()), span = w.length, d = line.discount;
  return (
    <table className="mb-px table-fixed border-separate border-spacing-0 text-dense tabular-nums" style={{ width: w.reduce((a, b) => a + b, 0) }}>
      <colgroup>{w.map((x, i) => <col key={i} style={{ width: x }} />)}</colgroup>
      <thead>
        <tr className="h-7">
          <th scope="col" rowSpan={2} className={`${TH} ${PIN_NAME} top-0 z-30 border-b border-card-border px-3 pb-1.5 text-left align-bottom`}>
            <span className="block truncate text-fg-muted">Participant</span>
            <span className="block truncate text-small text-fg-faint">{prefix ? `${prefix}…` : "name"}</span></th>
          <th scope="col" rowSpan={2} className={`${TH} ${pinVerdict(narrow)} top-0 z-30 border-b border-card-border px-3 pb-1.5 text-left align-bottom text-fg-muted`}>
            <span className="block">Verdict</span><span className="block text-small text-fg-faint">both targets</span></th>
          <th scope="colgroup" colSpan={4} className={`${TH} sticky top-0 z-20 truncate border-b border-l border-line border-l-line px-3 pt-1.5 text-left font-semibold`}>
            Against the targets <span className="ml-2 text-small font-normal text-fg-faint">
              {t ? `return ≥ ${pctTarget(t.annual_return)} · DD ≤ ${pctTarget(t.max_drawdown)}, target at mid-track` : "no targets set"}</span></th>
          <th scope="colgroup" colSpan={cols.length} className={`${TH} sticky top-0 z-20 truncate border-b border-l border-line border-l-line pt-1.5 pr-2 pl-3 text-left font-semibold`}>
            Each segment replayed from flat <span className="ml-2 text-small font-normal text-fg-faint">{metric === "sharpe_365" ? "Sharpe over return" : "return over DD"}</span></th>
        </tr>
        <tr>
          <Head label="Veto years" sub="median · worst DD" className="border-l border-l-line px-3 text-left" />
          <Head label="Years" sub="whole·profit·meet" />
          <Head label="Holdout" sub="return · DD" />
          <Head label="DSR" sub={d ? `${d.trials} / ${d.trials_with_prior ?? "–"}` : "trials"} />
          {cols.map((c, i) => <Head key={c.id} label={c.none ? <span className="text-fg-ghost">{c.label}</span> : c.label} sub={c.sub} className={`text-center ${i === 0 ? "border-l border-l-line" : ""}`} />)}
        </tr>
      </thead>
      <tbody>
        {groups.map((g) => {
          const [word, tone] = VERDICT(g.verdict);
          return [
            <tr key={`g${g.verdict}`}>
              <td colSpan={span} className="h-8 border-b border-card-border bg-island-alt px-3">
                <span className="sticky left-3 inline-flex items-baseline gap-3 whitespace-nowrap">
                  <span className={`text-small font-semibold tracking-wider uppercase ${tone}`}>{word} <span className="text-fg-muted">{g.rows.length}</span></span>
                  <span className="text-small text-fg-faint">{groupNote(g)}</span></span>
              </td>
            </tr>,
            ...g.rows.map((r) => (
              <tr key={r.run} className="h-12 *:border-b *:border-line last:*:border-b-0 hover:bg-row-hover">
                <NameCell row={r} name={shortName(r, prefix)} near={r === near} />
                <VerdictCell row={r} line={line} />
                <VetoMeters row={r} line={line} />
                <YearsCell row={r} />
                <HoldoutMeters row={r} line={line} />
                <DsrCell row={r} line={line} />
                {cols.map((c, i) => <SegmentCell key={c.id} row={r} column={c} line={line} metric={metric} shortDays={shortDays} picked={picked} first={i === 0} />)}
              </tr>
            )),
          ];
        })}
        {hiddenWords(hidden) && <tr><td colSpan={span} className="px-3 pt-2 pb-1"><span className="sticky left-3 text-small text-fg-faint">{hiddenWords(hidden)}</span></td></tr>}
      </tbody>
    </table>
  );
}
