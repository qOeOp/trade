import type { ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { priorTrials, type Metric } from "../../model/history";
import { binding, closest, meter, hiddenWords, lineAnswer, needWords, partReading, pctTarget, points, segmentReturns, shortName, widths, type Column, type Group } from "../../model/historyLine";
import { verdictCounts, type Part } from "../../model/historyReading";
import { Icon } from "../../icons/Icon";
import { Tip } from "../../ui/Tip";
import { activates } from "../../ui/activates";
import { ReplayBar, SegmentLine, TargetMeter } from "../ProgressMarks";
import { LineSummary, type Picked } from "./LinePanels";
import { LineTable } from "./LineTable";
import { Badge, LeftOut, PriorTip } from "./LineTips";
import { useNarrow, usePaneWidth } from "./narrow";

/** The replayed column's width at the head rows' right end. */
const REPLAYED = 216;
/** The head rows' grid: the line, its answer, the closest participant, its lowest return and its deepest drawdown at
 *  widths of their own, the deepest drawdown ending where the table's first segment does, then over the other segments
 *  the line of the closest one's returns and the replays at the right end; a narrow pane drops the line of returns. */
const HEAD = [248, 176, 176, 192] as const, HEAD_NARROW = [248, 176, 160, 176] as const;
function useGrid(cols: readonly Column[]): { template: string; narrow: boolean } {
  const narrow = useNarrow(), w = widths(cols, narrow, usePaneWidth()), tiles = w.slice(9).reduce((a, b) => a + b, 0);
  const head = narrow ? HEAD_NARROW : HEAD, lead = w.slice(0, 9).reduce((a, b) => a + b, 0) - head.reduce((a, b) => a + b, 0);
  return { template: [...head, lead, ...(narrow ? [tiles] : [tiles - REPLAYED, REPLAYED])].map((x) => `${x}px`).join(" "), narrow };
}

/** A head row's cell, the first on the row's inset; RULE opens a group of them (the closest one's readings, its line). */
const CELL = "flex min-w-0 items-center gap-2 overflow-hidden px-2 whitespace-nowrap first:pl-0";
const RULE = "col-rule pl-3";

/** The column heads over the head rows, raised, in the text colour. */
export function HeadColumns({ cols }: { cols: readonly Column[] }) {
  const { template, narrow } = useGrid(cols);
  const heads = ["Line", "Answer", "Closest participant", "Lowest return", "Deepest DD", ...(narrow ? [] : ["By segment"]), "Replayed"];
  return (
    <div className="grid h-9 border-b border-line-strong bg-island-alt px-4 font-medium text-fg" style={{ gridTemplateColumns: template }}>
      {heads.map((h, i) => <div key={h} className={`${CELL} ${i === heads.length - 1 ? "justify-end" : ""} ${i === 2 || (i === 5 && !narrow) ? RULE : ""}`}>{h === "By segment"
        ? <Tip content="The closest participant's annual return in each segment, oldest first; the dashed line is the return target"><span className="underline decoration-fg-ghost decoration-dotted underline-offset-4">By segment</span></Tip> : h}</div>)}
    </div>
  );
}

const TONE = { meets: "text-meets-fg", misses: "text-misses-fg", none: "text-fg-muted" } as const;
const word = (r: HistoryRow): readonly [string, string] => (!r.summary ? ["No verdict", "text-fail-fg"] : r.summary.meets_targets === true ? ["Meets", "text-meets-fg"]
  : r.summary.meets_targets === false ? ["Misses", "text-misses-fg"] : ["Undecided", "text-fg-muted"]);

/** A line's head row: its name and state, its answer with the verdicts counted, its closest participant and that one's
 *  verdict, lowest return and deepest drawdown as target meters with the part each comes from, the line of its returns
 *  over the segments and the line's replays. A click opens or closes the line. */
function Head({ line, cols, near, prefix, hidden, open, toggle }: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string; hidden: Hidden; open: boolean; toggle: () => void }) {
  const { template, narrow } = useGrid(cols), c = verdictCounts(line), a = lineAnswer(line), t = line.targets, p = line.progress;
  const b = near ? binding(near) : { ret: null, dd: null }, [w, tone] = near ? word(near) : ["", ""];
  // Each part of a meter in a slot of its own, so the reading's end, the track, the gap and the part line up down the rows.
  const reading = (x: { part: Part; value: number } | null, kind: "return" | "DD", target: number | null | undefined, slot: string) =>
    <div className={`${CELL} gap-1.5`}>{x ? <><TargetMeter value={x.value} target={target} kind={kind} slot={slot} />
      <span data-part={`${slot}-gap`} className="w-9 shrink-0 text-right text-small text-misses-fg/85 tabular-nums">{target != null && !meter(x.value, target, kind).ok ? points(x.value - target) : ""}</span>
      <span data-part={`${slot}-part`} className="min-w-0 truncate text-small text-fg-faint">{x.part}</span></> : <span className="text-fg-ghost">–</span>}</div>;
  return (
    <div role="button" {...activates(toggle)} aria-expanded={open} className={`grid h-11 cursor-pointer px-4 outline-none hover:bg-row-hover focus-visible:bg-row-hover ${open ? "bg-island-alt" : ""}`}
         style={{ gridTemplateColumns: template }}>
      <div className="flex min-w-0 items-center gap-1.5 overflow-hidden pr-1 pl-0 whitespace-nowrap">
        <span className="-mr-1.5 -ml-4 flex w-4 shrink-0 justify-center text-fg-muted"><Icon name={open ? "chevron-down" : "chevron-right"} size={12} /></span>
        <Tip content={line.image ? `Every segment is replayed on a corrected runtime image (${line.image.split("@").pop()?.slice(0, 19)}); the runs before the move are not read` : null}>
          <span className="truncate text-ui font-semibold">{line.line}</span></Tip>
        <Badge>{line.closed ? "Closed" : "Closing"}</Badge>
      </div>
      <div className="flex min-w-0 items-center gap-1.5 overflow-hidden pr-1 pl-2 whitespace-nowrap"><span className={`min-w-0 flex-1 truncate font-semibold ${TONE[a.tone]}`}>{a.text}</span>
        <Tip content={`${a.text}: ${c.meets} meet · ${c.misses} ${c.misses === 1 ? "miss" : "misses"} · ${c.undecided} undecided`}>
          <span data-part="answer-counts" className="w-11 shrink-0 text-right text-small tabular-nums"><span className="text-meets-fg">{c.meets}</span><span className="text-fg-faint">·</span><span className="text-misses-fg">{c.misses}</span><span className="text-fg-faint">·</span><span className="text-fg-muted">{c.undecided}</span></span></Tip></div>
      {near ? <>
        <div className={`${CELL} ${RULE}`}><Tip content={near.candidate ?? near.source_sha256}><span className="min-w-0 flex-1 truncate font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          <span data-part="closest-verdict" className={`w-[72px] shrink-0 ${tone}`}>{w}</span></div>
        {reading(b.ret, "return", t?.annual_return, "lowest")}
        {reading(b.dd, "DD", t?.max_drawdown, "deepest")}
        {!narrow && <div className={`${CELL} ${RULE}`}><SegmentLine values={segmentReturns(near, cols)} target={t?.annual_return} /></div>}
      </> : <div className={`${CELL} ${RULE}`} style={{ gridColumn: narrow ? "3 / span 3" : "3 / span 4" }}>
        <span className="truncate text-fg-faint">{noClosest(line, hidden)}</span></div>}
      <div className={`${CELL} justify-end`}>
        {p ? <><ReplayBar valid={p.with_run - p.invalid} invalid={p.invalid} total={p.segments} slot="replayed-bar" />
          <Tip content={`${p.with_run} of ${p.segments} planned segments replayed`}><span data-part="replayed-count" className="w-14 shrink-0 text-right tabular-nums">{p.with_run}<span className="text-fg-faint">/{p.segments}</span></span></Tip>
          <span data-part="replayed-invalid" className="flex w-20 shrink-0 justify-end">{p.invalid ? <Badge fail>{p.invalid} invalid</Badge> : <span className="text-fg-ghost">–</span>}</span></> : <span className="text-fg-ghost">–</span>}
      </div>
    </div>
  );
}

type Hidden = { meets: number; misses: number; undecided: number };
/** Why a line has no closest participant: no targets, its read rows all hidden by the page's filters, or none read. */
function noClosest(line: HistoryLine, hidden: Hidden): string {
  if (!line.targets) return "Set the line's targets to judge its participants";
  if (closest(line) !== null) return `Every participant read is hidden · ${hiddenWords(hidden)}`;
  return "No readings yet · the closest participant shows once a veto or holdout part is read";
}

/** The closest participant's part in words: each target short and its gap, that it holds, or why it is not judged. */
function partWords(row: HistoryRow, line: HistoryLine, part: Part): ReactNode {
  const r = partReading(row, line.targets, part), name = part === "veto" ? "veto years" : "holdout";
  if (r.short.length) return r.short.map((f, i) => <span key={f.measure}>{i > 0 && ", "}{name} {f.measure} <span className="text-misses-fg">{points(f.gap)} pts</span></span>);
  if (r.holds) {
    const verb = part === "veto" ? "hold" : "holds", u = r.unread[0];
    if (!u) return <span>{name} <span className="text-meets-fg">{verb}</span></span>;
    return <span>{name} <span className="text-meets-fg">{verb} on {u.measure === "return" ? "DD" : "return"} alone</span> ({u.measure} not read{u.why ? `: ${u.why}` : ""})</span>;
  }
  return <span>{name} not judged{r.why ? ` · ${r.why}` : ""}</span>;
}

/** An opened line: a line on its closest participant and its counts, its table, then its closing summary folded. */
function Body({ line, cols, near, prefix, groups, metric, shortDays, picked, hidden, summary }: {
  line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string; groups: readonly Group[]; metric: Metric; shortDays: number;
  picked: Picked; hidden: { meets: number; misses: number; undecided: number }; summary: string | null | undefined;
}) {
  const left = line.without_economic_evidence ?? [], n = priorTrials(line), t = line.targets;
  const waits = near?.summary && near.summary.meets_targets === null ? needWords(near.summary.missing) : [];
  return (
    <div className="border-t border-line bg-island pb-4">
      <div className="sticky left-0 flex h-9 w-[calc(100cqw-18px)] items-center gap-3 px-4 whitespace-nowrap text-fg-faint">
        <span className="min-w-0 flex-1 truncate">{near ? <>closest <Tip content={near.candidate ?? near.source_sha256}><span className="font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          {" · "}{partWords(near, line, "veto")}{" · "}{partWords(near, line, "holdout")}{waits.length > 0 && ` · waits on ${waits.join(", ")}`}</>
          : t ? `${noClosest(line, hidden)} · targets return ≥ ${pctTarget(t.annual_return)}, DD ≤ ${pctTarget(t.max_drawdown)}` : "no targets set"}</span>
        <span className="shrink-0">{plural(line.participants, "participant")} · {plural(line.research_trials, "research trial")} · </span>
        <Tip content={<PriorTip line={line} />}><span className="shrink-0 underline decoration-fg-ghost decoration-dotted underline-offset-4">{n == null ? "holdout searches unknown" : `${n} holdout search${n === 1 ? "" : "es"}`}</span></Tip>
        <Tip content={left.length ? <LeftOut left={left} /> : null}><span className="shrink-0">· {line.without_economic_evidence === undefined ? "left out unknown" : `${left.length || "none"} left out`}</span></Tip>
      </div>
      <div className="px-4"><LineTable line={line} cols={cols} groups={groups} prefix={prefix} near={near} metric={metric} shortDays={shortDays} picked={picked} hidden={hidden} /></div>
      {summary && <LineSummary text={summary} />}
    </div>
  );
}

/** One line of the page: its head row, and when open its body. */
export function LineRow(props: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string; groups: readonly Group[]; metric: Metric;
  shortDays: number; picked: Picked; hidden: { meets: number; misses: number; undecided: number }; summary: string | null | undefined; open: boolean; toggle: () => void }) {
  return (
    <div className="border-b border-line last:border-b-0">
      <Head line={props.line} cols={props.cols} near={props.near} prefix={props.prefix} hidden={props.hidden} open={props.open} toggle={props.toggle} />
      {props.open && <Body {...props} />}
    </div>
  );
}
