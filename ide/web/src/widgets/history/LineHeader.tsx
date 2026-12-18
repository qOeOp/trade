import type { ReactNode } from "react";
import { MISSING, plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { priorGroups, priorTrials } from "../../model/history";
import { invalidAt, needWords, partReading, pctTarget, pctTo, points, widths, type Column } from "../../model/historyLine";
import { tileWord, verdictCounts, type Part } from "../../model/historyReading";
import { NearMark } from "../../ui/HistoryTile";
import { Tip } from "../../ui/Tip";
import { Counts, ProgressBar } from "./Meter";
import { useNarrow, usePaneWidth } from "./narrow";

/** The holdout's earlier searches in this ledger, which the holdout verdict and the deflated Sharpe are to be read
 *  with, counted by line and purpose and by instrument (never listed). The deflated Sharpe counts only this line's
 *  participants. */
/** The instruments named, at most six, sorted, then how many more: "BTCUSDT, ETHUSDT +412 more". */
const instrumentWords = (names: readonly string[]) => {
  const sorted = [...names].sort(), shown = sorted.slice(0, 6).join(", ");
  return sorted.length > 6 ? `${shown} +${sorted.length - 6} more` : shown;
};
export function PriorTip({ line, lead }: { line: HistoryLine; lead?: string }) {
  const n = priorTrials(line), groups = priorGroups(line), p = line.holdout_prior_trials;
  return (
    <div className="space-y-0.5">
      {lead && <p>{lead}</p>}
      <p className="font-semibold">Earlier searches of this holdout</p>
      {n == null ? <p>Not read: the history test gave no count for this line</p>
        : <p>{n === 0 ? "No counted trial in this ledger overlapped the holdout" : `${plural(n, "counted trial")} on the line's instruments overlapped the holdout`}
            {p && p.instruments.length > 0 && ` (${instrumentWords(p.instruments)})`}; its own history trials are left out</p>}
      {groups.map((g) => <p key={g}>{g}</p>)}
      <p>Searches outside this ledger are not counted, so none here does not mean the holdout is unseen. The DSR column's second figure adds these searches to the participants as trials.</p>
    </div>
  );
}

/** The participants a line's test leaves out for want of economic evidence now, with the reasons. */
function LeftOut({ left }: { left: NonNullable<HistoryLine["without_economic_evidence"]> }) {
  return (
    <div className="space-y-0.5">
      <p className="font-semibold">Left out: no economic evidence</p>
      <p>A participant whose latest research run has none now (a failed source review, no real activity) is not replayed or judged here: no row, no reading.</p>
      {left.map((l) => <p key={l.run}>{l.candidate ?? l.source_sha256.slice(0, 12)}: {l.reasons.join("; ") || MISSING}</p>)}
    </div>
  );
}

const ROW = "flex min-w-0 items-center gap-1.5 overflow-hidden whitespace-nowrap";
/** One cell of the header's grid, at a column and row, spanning columns; its text never wraps. */
const At = ({ col, row, span = 1, className = "px-2", children }: { col: number; row: number; span?: number; className?: string; children?: ReactNode }) =>
  <div className={`${ROW} ${className}`} style={{ gridColumn: `${col} / span ${span}`, gridRow: row }}>{children}</div>;

/** One reading of a part of the closest participant: "veto DD 18.6% > 15% +3.6 pts", that it holds, or why not judged. */
function partLines({ row, line, part, narrow }: { row: HistoryRow; line: HistoryLine; part: Part; narrow: boolean }) {
  const r = partReading(row, line.targets, part);
  if (r.short.length) return r.short.slice(0, 2).map((f) => (
    <Tip key={f.measure} content={`${part} ${f.measure} ${pctTo(f.value, 2)} ${f.measure === "return" ? "<" : ">"} ${pctTarget(f.target)}`}>
      <span className="truncate"><span className="text-fg-faint">{part}</span> {f.measure} <span className="font-semibold text-misses-fg">{pctTo(f.value, 1)}</span>{" "}
        <span className="text-misses-fg">{points(f.gap)}{narrow ? "" : " pts"}</span></span></Tip>));
  if (r.holds && r.unread.length) {
    const held = r.unread.some((u) => u.measure === "return") ? "DD" : "return", u = r.unread.map((x) => `${x.measure} not read${x.why ? ` (${x.why})` : ""}`).join(" · ");
    return [<span key="ok" className="truncate"><span className="text-fg-faint">{part}</span> <span className="text-meets-fg">{r.unread.length > 1 ? "holds" : `${held} holds`}</span></span>,
      <span key="unread" className="truncate text-fg-faint">{u}</span>];
  }
  if (r.holds) return [<span key="ok" className="truncate"><span className="text-fg-faint">{part}</span> <span className="text-meets-fg">holds both targets</span></span>];
  const said = r.why === "invalid" || r.why === "cut short" ? `${r.why}: not judged` : r.why === "no whole veto year" ? "not judged: no whole year" : r.why ?? "misses";
  return [<span key="why" className="truncate text-fg-faint">{part} {said}</span>];
}

/** A line's header on the table's own column grid, in three bands of four fixed rows: who took part (pinned with the
 *  participant and verdict columns), the answer and the closest participant's readings over the target columns, and
 *  the replays over the segment tiles, each column's invalid runs and their causes over that column. */
export function LineHeader({ line, cols, near, prefix }: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string }) {
  const narrow = useNarrow(), fill = usePaneWidth(), c = verdictCounts(line), p = line.progress, left = line.without_economic_evidence ?? [], n = priorTrials(line);
  const waits = near?.summary && near.summary.meets_targets === null ? needWords(near.summary.missing) : [];
  const name = near ? (near.candidate ?? near.source_sha256.slice(0, 12)) : null, short = name && prefix && name.startsWith(prefix) ? name.slice(prefix.length) : name;
  const veto = near ? partLines({ row: near, line, part: "veto", narrow }) : [], held = near ? partLines({ row: near, line, part: "holdout", narrow }) : [];
  const forward = cols.some((x) => x.kind === "forward");
  // One row per cause, its count beside it when a column has more than one.
  const invalid = cols.map((col) => (col.kind === "holdout_year" ? null : invalidAt(line, col)));
  const lines = (x: ReturnType<typeof invalidAt> | null) => (!x ? [] : x.causes.slice(0, 2).map(([w, k]) => [tileWord(w), x.causes.length > 1 ? String(k) : ""] as const));
  return (
    <div className="grid w-max pb-3" style={{ gridTemplateColumns: widths(cols, narrow, fill).map((w) => `${w}px`).join(" "), gridTemplateRows: "32px 20px 20px 20px" }}>
      <div className="sticky left-0 z-10 grid min-w-0 grid-rows-subgrid bg-island pl-2 text-dense" style={{ gridColumn: "1 / span 2", gridRow: "1 / span 4" }}>
        <Tip content={line.image ? `Every segment is replayed on a corrected runtime image (${line.image.split("@").pop()?.slice(0, 19)}); the runs before the move are not read` : null}>
          <h2 className="truncate pt-1 text-h1 font-bold">{line.line}</h2></Tip>
        <div className={ROW}>
          <span className="rounded-xs bg-pressed px-1.5 text-badge">{line.closed ? "Closed" : "Closing"}</span><Counts line={line} words /></div>
        <div className={`${ROW} text-fg-muted`}>{plural(line.participants, "participant")}<span className="text-fg-faint">· {line.research_trials} research trials</span></div>
        <div className={`${ROW} text-fg-faint`}>
          <Tip content={<PriorTip line={line} />}><span>{n == null ? "holdout searches unknown" : `${n} holdout ${n === 1 ? "search" : "searches"}`}</span></Tip>·
          <Tip content={left.length ? <LeftOut left={left} /> : null}><span>{line.without_economic_evidence === undefined ? "left out unknown" : `${left.length || "none"} left out`}</span></Tip></div>
      </div>
      <At col={3} row={1} span={4} className="px-2 text-value font-semibold">
        {!line.targets ? <span className="text-fg-faint">No targets set</span> : c.meets
          ? <span className="text-meets-fg">{c.meets} of {line.rows.length} meet the targets</span> : c.undecided
          ? <span className="text-misses-fg">None meets yet<span className="font-normal text-fg-muted"> · {c.undecided} undecided</span></span>
          : <span className="text-misses-fg">No participant meets the targets</span>}</At>
      <At col={3} row={2} span={4}>
        {near && <><NearMark className="h-3 shrink-0" /><span className="text-fg-faint">Closest</span>
          <Tip content={name}><span className="font-semibold">{short}</span></Tip>
          {waits.length > 0 && <span className="truncate text-fg-faint">waits on {waits.join(", ")}</span>}</>}</At>
      {[0, 1].map((i) => [
        <At key={`v${i}`} col={3} row={3 + i} span={2}>{veto[i]}</At>,
        <At key={`h${i}`} col={5} row={3 + i} span={2}>{held[i]}</At>])}
      <At col={7} row={1} span={cols.length} className="overflow-visible! border-l border-line-strong pr-2 pl-3">
        {p ? <><span className="text-fg-faint">Segments replayed</span> {p.with_run} of {p.segments}<ProgressBar line={line} width={64} /></> : <span className="text-fg-faint">Segments replayed</span>}
        {!forward && <span className="text-fg-faint">· no forward part</span>}</At>
      {cols.map((col, i) => {
        const x = invalid[i] ?? null, edge = i === 0 ? "border-l border-line-strong" : "", said = lines(x);
        return [
          <At key={`${col.id}n`} col={7 + i} row={2} className={`justify-center px-0.5 text-small ${edge}`}>
            {x && x.count > 0 && <span className="font-semibold text-fail-fg">{x.count} invalid</span>}</At>,
          ...Array.from({ length: 2 }, (_, j) => {
            const [word, count] = said[j] ?? [];
            return <At key={`${col.id}c${j}`} col={7 + i} row={3 + j} className={`justify-center px-0.5 text-small ${edge}`}>
              {word && <><span className="truncate text-fail-fg">{word}</span>{count && <span className="shrink-0 text-fg-faint">{count}</span>}</>}</At>;
          })];
      })}
    </div>
  );
}
