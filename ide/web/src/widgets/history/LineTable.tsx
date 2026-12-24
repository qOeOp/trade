import type { CSSProperties, ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import type { Metric } from "../../model/history";
import { invalidAt, REREAD, shortName, widths, type Column, type Group, type Texts } from "../../model/historyLine";
import { tileWord } from "../../model/historyReading";
import { Tip } from "../../ui/Tip";
import type { Picked } from "./LinePanels";
import { Badge } from "./LineTips";
import { usePaneWidth } from "./narrow";
import { CLOSES, HoldoutCells, NameCell, OPENS, PIN, VerdictCell, VetoCells, ZONE_HEAD } from "./RowCells";
import { SegmentCell } from "./SegmentCell";

/** What marks a label as a column's head: a light blue dashed line under it. */
const HEADS = "underline decoration-link decoration-dashed underline-offset-4";
/** A head cell: its label, a tip with what it means when the label alone does not say, and after it small notes. */
const Head = ({ span = 1, at, zone, opens = false, closes = false, bold = false, tip, note, children }: { span?: number; at: 0 | 1 | 2 | 5; zone: string; opens?: boolean; closes?: boolean; bold?: boolean; tip?: ReactNode; note?: ReactNode; children: ReactNode }) => (
  <th scope={span > 1 ? "colgroup" : "col"} colSpan={span} className={`${PIN[at]} h-8 border-y border-line-strong px-2 text-left whitespace-nowrap ${bold ? "font-bold text-fg" : "font-medium text-fg-muted"} ${zone} ${opens ? OPENS : ""} ${closes ? CLOSES : ""}`}>
    <Tip content={tip}><span className="block"><span className={HEADS}>{children}</span>
      {note && <span className="ml-2 text-small font-normal text-fg-faint">{note}</span>}</span></Tip></th>
);

/** A segment column's head label, short enough for its slot; the tip has its whole name and dates. */
const slotLabel = (c: Column) => (c.kind === "development" ? "Dev" : c.label);

/** A segment column's head cell. */
export const SEGMENT_HEAD = "h-8 overflow-hidden border-y border-line-strong px-0.5 font-medium whitespace-nowrap text-fg-muted";

/** The table's frame, which a line being read already draws (LoadingLines): `table-layout: fixed`, the head row that names
 *  each zone with its gate, `segments` the segment columns' heads. The zones before the segments stay in place while the
 *  segments scroll under them, unless the pane is too narrow for both: then the whole table scrolls. */
export function TableFrame({ count, texts, tips = {}, segments, children }: {
  count: number; texts: Texts; tips?: { participant?: ReactNode; verdict?: ReactNode; veto?: ReactNode; holdout?: ReactNode }; segments: ReactNode; children: ReactNode;
}) {
  const { left, slot, pinned } = widths(count, texts, usePaneWidth()), held = left.reduce((a, b) => a + b, 0);
  const offsets = Object.fromEntries(left.map((_, i) => [`--pin-${i}`, `${left.slice(0, i).reduce((a, b) => a + b, 0)}px`])) as CSSProperties;
  return (
    <div className="sticky left-0 w-[calc(100cqw-18px)] px-4">
    <div className="overflow-x-auto" style={{ scrollPaddingLeft: pinned ? held : 0 }}>
    <table data-pinned={pinned || undefined} className="table-fixed border-separate border-spacing-0 text-dense tabular-nums" style={{ ...offsets, width: held + slot * count }}>
      <colgroup>{[...left, ...Array.from({ length: count }, () => slot)].map((x, i) => <col key={i} style={{ width: x }} />)}</colgroup>
      <thead>
        <tr>
          <Head at={0} zone={ZONE_HEAD.participant} tip={tips.participant}>Participant</Head>
          <Head at={1} zone={ZONE_HEAD.participant} tip={tips.verdict}>Verdict</Head>
          <Head span={3} at={2} zone={ZONE_HEAD.veto} opens bold note="every year ≥ 0" tip={tips.veto}>Veto years</Head>
          <Head span={3} at={5} zone={ZONE_HEAD.holdout} opens closes bold note="DSR ≥ 0.50" tip={tips.holdout}>Holdout</Head>
          {segments}
        </tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
    </div>
    </div>
  );
}

/** One line's participants against its own columns, in zones: the participant and its verdict, the veto years, the
 *  holdout, then each segment replayed from flat. Each reading carries its own key; the rows run in their verdict groups'
 *  order, passes, fails, then undecided, with no row between groups, as the verdict column says which each is in. */
export function LineTable({ line, cols, texts, groups, prefix, near, metric, shortDays, picked }: {
  line: HistoryLine; cols: readonly Column[]; texts: Texts; groups: readonly Group[]; prefix: string; near: HistoryRow | null; metric: Metric; shortDays: number;
  picked: Picked;
}) {
  const d = line.discount, tips = {
    participant: prefix ? `Names without the line's prefix ${prefix}` : null,
    verdict: line.reread ? `The closing rule, on the veto years and the holdout. ${REREAD}` : "The closing rule, on the veto years and the holdout",
    veto: "The worst whole veto year's annual return against the rule (every whole year at least 0), then the worst mark drawdown and whole years · profitable · losing and the worst day, readings only",
    holdout: `The holdout's deflated Sharpe over ${d ? `${d.trials_with_prior ?? "–"} trials (${d.trials} participants with the earlier holdout searches)` : "the participants with the earlier holdout searches"} against the gate (at least 0.50), then its annual return and mark drawdown, readings only`,
  };
  return (
    <TableFrame count={cols.length} texts={texts} tips={tips} segments={cols.map((c) => {
          const x = c.kind === "holdout_year" || c.none ? null : invalidAt(line, c);
          const tip = c.none ? "No such segment on this line" : <div className="space-y-0.5"><p className="font-semibold">{c.kind === "development" ? "Development period" : c.label} · {c.sub}</p>
            <p className="text-fg-faint">Each tile: {metric === "sharpe_365" ? "Sharpe over return" : "return over DD"}</p>
            {x && x.count > 0 && <p className="text-fail-fg">{plural(x.count, "invalid run")}: {x.causes.map(([k, n]) => `${tileWord(k)} ${n}`).join(" · ")}</p>}</div>;
          return (
            <th key={c.id} scope="col" className={SEGMENT_HEAD}>
              <Tip content={tip}><span className="flex items-center justify-center gap-1"><span className={`truncate ${c.none ? "text-fg-ghost" : HEADS}`}>{slotLabel(c)}</span>
                {x && x.count > 0 && <Badge fail>{x.count}</Badge>}</span></Tip></th>
          );
        })}>
      {groups.flatMap((g) => g.rows).map((r) => (
        <tr key={r.run} className="h-11 [--row:transparent] *:border-b *:border-line hover:bg-row-hover hover:[--row:var(--row-hover)]">
          <NameCell row={r} name={shortName(r, prefix)} near={r === near} />
          <VerdictCell row={r} />
          <VetoCells row={r} />
          <HoldoutCells row={r} line={line} />
          {cols.map((c) => <SegmentCell key={c.id} row={r} column={c} line={line} metric={metric} shortDays={shortDays} picked={picked} />)}
        </tr>
      ))}
    </TableFrame>
  );
}
