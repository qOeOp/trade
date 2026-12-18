import type { ReactNode } from "react";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { binding, closest, commonPrefix, shortName } from "../../model/historyLine";
import { HistoryTile } from "../../ui/HistoryTile";
import { TextButton } from "../../ui/TextButton";
import { Tip } from "../../ui/Tip";
import { Counts, Meter, ProgressBar, VerdictBar } from "./Meter";
import { useNarrow } from "./narrow";

/** The id of a line's section, for the overview to scroll to. */
export const sectionId = (line: string) => `history-${line}`;

/** The overview's column groups and their rule: who (the line), the verdicts, the closest participant against the
 *  targets, the replays; a column opening a group draws the rule on its left. */
const GROUPS = [["", 1], ["Verdicts", 2], ["Closest participant", 2], ["Replays", 1]] as const;
const OPENS = new Set([1, 3, 5]);
const RULE = "border-l border-line-strong";
const TD = "h-10 border-b border-line px-3 text-left align-middle whitespace-nowrap overflow-hidden";
const td = (i: number) => `${TD} ${OPENS.has(i) ? RULE : ""}`;

/** One line's answer: its verdicts as shares, the closest participant among the rows its table lists (`off`: hidden by the filters) and its verdict, that participant's lowest
 *  return and deepest drawdown as target meters with the part each comes from, and how far the replays are. */
function OverviewRow({ line, off }: { line: HistoryLine; off: (r: HistoryRow) => boolean }) {
  const narrow = useNarrow();
  const near = closest(line, line.rows.filter((r) => !off(r))), s = near?.summary, t = line.targets, p = line.progress, b = near ? binding(near) : { ret: null, dd: null };
  const verdict = !s ? null : s.meets_targets === true ? <span className="font-semibold text-meets-fg">Meets</span>
    : s.meets_targets === false ? <span className="font-semibold text-misses-fg">Misses</span> : <span className="text-fg-muted">Undecided</span>;
  // One unit: the track, the reading, then the part it comes from.
  const metered = (x: { part: string; value: number } | null, kind: "return" | "DD", target: number | null | undefined): ReactNode =>
    x ? <span className="inline-flex items-center gap-2"><Meter value={x.value} target={target} kind={kind} track={narrow ? 40 : 72} />{!narrow && <span className="text-small text-fg-faint">{x.part}</span>}</span>
      : <span className="text-fg-ghost">–</span>;
  return (
    <tr className="hover:bg-row-hover">
      <th scope="row" className={`${td(0)} font-semibold`}>
        <span className="inline-flex items-center gap-2">
          <TextButton quiet className="text-ui font-semibold" onClick={() => document.getElementById(sectionId(line.line))?.scrollIntoView({ block: "start" })}>{line.line}</TextButton>
          <span className="rounded-xs bg-pressed px-1.5 text-badge font-normal">{line.closed ? "Closed" : "Closing"}</span></span></th>
      <td className={td(1)}><span className="inline-flex items-center gap-3">{!narrow && <VerdictBar line={line} width={120} />}<Counts line={line} /></span></td>
      <td className={td(2)}>{near ? <span className="inline-flex items-baseline gap-2">
        <Tip content={near.candidate ?? near.source_sha256}><span>{shortName(near, commonPrefix(line.rows.map((r) => r.candidate)))}</span></Tip>{verdict}</span>
        : <span className="text-fg-ghost">{t ? "–" : "no targets set"}</span>}</td>
      <td className={td(3)}>{metered(b.ret, "return", t?.annual_return)}</td>
      <td className={td(4)}>{metered(b.dd, "DD", t?.max_drawdown)}</td>
      <td className={td(5)}>{p && <span className="inline-flex items-center gap-3">{!narrow && <ProgressBar line={line} width={120} />}<span className="text-fg-muted">{p.with_run}/{p.segments}</span>
        {p.invalid ? <span className="text-fail-fg">{p.invalid} invalid</span> : <span className="text-fg-faint">0 invalid</span>}</span>}</td>
    </tr>
  );
}

/** A legend entry: its sample in a fixed box, so the words of every entry start on one edge, then what it means. */
const Key = ({ sample, children }: { sample: ReactNode; children: ReactNode }) =>
  <div className="flex min-w-0 items-center gap-3"><span className="flex w-14 shrink-0 justify-center">{sample}</span><span className="min-w-0 truncate">{children}</span></div>;

/** What the marks mean, once for the page, as a grid. */
function Legend({ shortDays }: { shortDays: number }) {
  return (
    <div className="mt-4 grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-x-6 gap-y-2 text-small text-fg-faint">
      <Key sample={<span className="relative inline-block h-1.5 w-10 rounded-xs bg-grid"><span className="absolute -inset-y-[3px] left-1/2 w-px bg-fg-muted" /></span>}>the target, at mid-track</Key>
      <Key sample={<span className="h-1.5 w-10 rounded-xs bg-meets" />}>holds: a return past it, a DD short of it</Key>
      <Key sample={<span className="h-1.5 w-10 rounded-xs bg-misses" />}>short of the target</Key>
      <Key sample={<span>★</span>}>a segment a verdict reads meets both</Key>
      <Key sample={<HistoryTile small step={2} quiet={false} short={false} meets={false} partial>part</HistoryTile>}>part of a year</Key>
      <Key sample={<HistoryTile small step={null} quiet={false} short meets={false} partial={false}>short</HistoryTile>}>under {shortDays} days, not counted</Key>
      <Key sample={<HistoryTile small step={null} quiet invalid short={false} meets={false} partial={false}>Invalid</HistoryTile>}>invalid run, its cause under</Key>
    </div>
  );
}

/** The overview's columns as shares of the pane, so it fills the pane at any width; a narrow pane drops the bars and
 *  the parts' names and shortens the heads. */
const COLUMNS = [["Line", 19, 28, "Line"], ["Meet · miss · undecided", 15, 10, "Verdicts"],
                 ["Participant, its verdict", 17, 19, "Closest"], ["Lowest return", 15, 14, "Lowest return"],
                 ["Deepest DD", 15, 14, "Deepest DD"], ["Segments replayed", 19, 15, "Replayed"]] as const;

/** "Does any participant meet the targets?": one row per line, then the legend. */
export function Overview({ lines, shortDays, off }: { lines: readonly HistoryLine[]; shortDays: number; off: (r: HistoryRow) => boolean }) {
  const narrow = useNarrow();
  const th = "px-3 text-left font-normal whitespace-nowrap overflow-hidden";
  let at = 0;
  return (
    <section className="sticky left-0 w-[100cqw] px-3 pt-3 pb-6">
      <h3 className="mb-3 text-ui font-semibold">Does any participant meet the targets?</h3>
      <table className="w-full table-fixed border-separate border-spacing-0 text-dense tabular-nums">
        <colgroup>{COLUMNS.map(([h, wide, slim]) => <col key={h} style={{ width: `${narrow ? slim : wide}%` }} />)}</colgroup>
        <thead>
          <tr>{GROUPS.map(([g, n]) => { const i = at; at += n;
            return <th key={i} scope="colgroup" colSpan={n} className={`${th} border-b border-line pb-1 text-small font-semibold text-fg-muted ${OPENS.has(i) ? RULE : ""}`}>{g}</th>; })}</tr>
          <tr>{COLUMNS.map(([h, , , short], i) =>
            <th key={h} scope="col" className={`${th} truncate border-b border-line-strong pt-1.5 pb-1.5 text-small text-fg-faint ${OPENS.has(i) ? RULE : ""}`}>{narrow ? short : h}</th>)}</tr>
        </thead>
        <tbody>{lines.map((l) => <OverviewRow key={l.line} line={l} off={off} />)}</tbody>
      </table>
      <Legend shortDays={shortDays} />
    </section>
  );
}
