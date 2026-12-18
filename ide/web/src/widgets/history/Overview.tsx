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

const TD = "border-t border-line py-1.5 pr-3 text-left align-middle whitespace-nowrap";

/** One line's answer: its verdicts as shares, the closest participant among the rows its table lists (`off`: hidden by the filters) and its verdict, that participant's lowest
 *  return and deepest drawdown as target meters with the part each comes from, and how far the replays are. */
function OverviewRow({ line, off }: { line: HistoryLine; off: (r: HistoryRow) => boolean }) {
  const narrow = useNarrow();
  const near = closest(line, line.rows.filter((r) => !off(r))), s = near?.summary, t = line.targets, p = line.progress, b = near ? binding(near) : { ret: null, dd: null };
  const verdict = !s ? null : s.meets_targets === true ? <span className="font-semibold text-meets-fg">Meets</span>
    : s.meets_targets === false ? <span className="font-semibold text-misses-fg">Misses</span> : <span className="text-fg-muted">Undecided</span>;
  const metered = (x: { part: string; value: number } | null, kind: "return" | "DD", target: number | null | undefined): ReactNode =>
    x ? <span className="inline-flex items-center gap-1.5"><Meter value={x.value} target={target} kind={kind} track={narrow ? 40 : 88} />{!narrow && <span className="text-small text-fg-faint">{x.part}</span>}</span>
      : <span className="text-fg-ghost">–</span>;
  return (
    <tr>
      <th scope="row" className={`${TD} font-semibold`}>
        <span className="inline-flex items-center gap-2">
          <TextButton quiet className="text-ui font-semibold" onClick={() => document.getElementById(sectionId(line.line))?.scrollIntoView({ block: "start" })}>{line.line}</TextButton>
          <span className="rounded-xs bg-pressed px-1.5 text-badge font-normal">{line.closed ? "Closed" : "Closing"}</span></span></th>
      <td className={TD}><span className="inline-flex items-center gap-2">{!narrow && <VerdictBar line={line} width={120} />}<Counts line={line} /></span></td>
      <td className={TD}>{near ? <span className="inline-flex items-baseline gap-2">
        <Tip content={near.candidate ?? near.source_sha256}><span>{shortName(near, commonPrefix(line.rows.map((r) => r.candidate)))}</span></Tip>{verdict}</span>
        : <span className="text-fg-ghost">{t ? "–" : "no targets set"}</span>}</td>
      <td className={TD}>{metered(b.ret, "return", t?.annual_return)}</td>
      <td className={TD}>{metered(b.dd, "DD", t?.max_drawdown)}</td>
      <td className={TD}>{p && <span className="inline-flex items-center gap-2">{!narrow && <ProgressBar line={line} width={120} />}<span className="text-fg-muted">{p.with_run}/{p.segments}</span>
        <span className="text-fg-faint">·</span>{p.invalid ? <span className="text-fail-fg">{p.invalid} invalid</span> : <span className="text-fg-faint">0 invalid</span>}</span>}</td>
    </tr>
  );
}

/** What the marks mean, once for the page. */
function Legend({ shortDays }: { shortDays: number }) {
  const item = "inline-flex items-center gap-1.5";
  return (
    <p className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1 text-small text-fg-faint">
      <span className={item}><span className="relative inline-block h-2 w-6 rounded-xs bg-grid"><span className="absolute -inset-y-0.5 left-1/2 w-px bg-fg-muted" /></span>
        target at the middle of each track: a return bar must pass it, a DD bar must stop short of it</span>
      <span className={item}><span className="h-1 w-4 rounded-xs bg-meets" /> holds</span>
      <span className={item}><span className="h-1 w-4 rounded-xs bg-misses" /> short of the target</span>
      <span className={item}><HistoryTile small step={2} quiet={false} short={false} meets={false} partial>part</HistoryTile> part of a year</span>
      <span className={item}><HistoryTile small step={null} quiet={false} short meets={false} partial={false}>short</HistoryTile> under {shortDays} days</span>
      <span className={item}><HistoryTile small step={null} quiet invalid short={false} meets={false} partial={false}>No stop</HistoryTile> invalid, its cause</span>
      <span className={item}>★ a segment a verdict reads meets both</span>
    </p>
  );
}

/** The overview's columns: the line and the closest participant at their content's width, the bars and meters at
 *  fixed widths that hold their tracks, any slack left at the right edge; a narrow pane drops the bars and the parts'
 *  names and shortens the heads, so it fits without scrolling sideways. */
const COLUMNS = [["Line", "", "", "Line"], ["Meet · miss · undecided", "w-[220px]", "w-[100px]", "Verdicts"],
                 ["Closest participant, its verdict", "", "", "Closest"], ["Lowest return", "w-[224px]", "w-[128px]", "Lowest return"],
                 ["Deepest DD", "w-[224px]", "w-[128px]", "Deepest DD"], ["Segments replayed", "w-[264px]", "w-[140px]", "Replayed"]] as const;

/** "Does any participant meet the targets?": one row per line, then the legend. */
export function Overview({ lines, shortDays, off }: { lines: readonly HistoryLine[]; shortDays: number; off: (r: HistoryRow) => boolean }) {
  const narrow = useNarrow();
  const th = "pr-3 pb-1 text-left text-small font-normal text-fg-faint whitespace-nowrap";
  return (
    <section className="sticky left-0 w-[100cqw] overflow-x-auto px-3 pt-3 pb-6">
      <h3 className="mb-2 text-ui font-semibold">Does any participant meet the targets?</h3>
      <table className="border-separate border-spacing-0 text-dense tabular-nums">
        <thead><tr>{COLUMNS.map(([h, wide, slim, short]) =>
          <th key={h} scope="col" className={`${th} ${narrow ? slim : wide}`}>{narrow ? short : h}</th>)}</tr></thead>
        <tbody>{lines.map((l) => <OverviewRow key={l.line} line={l} off={off} />)}</tbody>
      </table>
      <Legend shortDays={shortDays} />
    </section>
  );
}
