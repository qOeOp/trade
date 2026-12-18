import type { ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { priorTrials, type Metric } from "../../model/history";
import { closest, hiddenWords, lineAnswer, needWords, partReading, partValues, pctTarget, pctTo, points, segmentReturns, shortName, unjudged, type Column, type Group, type Reading } from "../../model/historyLine";
import { causeWord, verdictCounts, type Part } from "../../model/historyReading";
import { Icon } from "../../icons/Icon";
import { Tip } from "../../ui/Tip";
import { activates } from "../../ui/activates";
import { ReplayBar, SegmentLine } from "../ProgressMarks";
import { LineSummary, type Picked } from "./LinePanels";
import { LineTable } from "./LineTable";
import { Badge, LeftOut, PriorTip } from "./LineTips";
import { useNarrow } from "./narrow";

/** The line list's columns, shared by its head and every line's head row (each a subgrid of it): the line, its answer,
 *  the closest participant, that one's veto and holdout return and drawdown, the line of its returns over the segments
 *  (its chart's width; dropped in a narrow pane) and the replays (their content's). The answer, the closest one and the
 *  readings take their content's width and share the rest, so nothing is cut and no column is left empty. */
export const listColumns = (narrow: boolean): string =>
  ["max-content", "minmax(max-content,1fr)", "minmax(max-content,1fr)", "repeat(4,minmax(max-content,0.8fr))", ...(narrow ? [] : ["184px"]), "max-content"].join(" ");

/** A head row's cell, the first on the row's inset; RULE opens a group of them (the closest one, its line). */
const CELL = "flex min-w-0 items-center px-2 whitespace-nowrap first:pl-0";
const RULE = "col-rule pl-3";
const ROW = "col-span-full grid grid-cols-subgrid";

/** The line list's column heads, raised; the targets in the reading heads when every line has the same. */
export function HeadColumns({ lines }: { lines: readonly HistoryLine[] }) {
  const narrow = useNarrow(), t = lines[0]?.targets;
  const same = !!t && lines.every((l) => l.targets?.annual_return === t.annual_return && l.targets?.max_drawdown === t.max_drawdown);
  const ret = same ? `≥ ${pctTarget(t.annual_return)}` : "", dd = same ? `≤ ${pctTarget(t.max_drawdown)}` : "";
  // A reading's head on two lines, the part over the measure and its target, so the column is as narrow as its values.
  const reading = (part: string, measure: string, target: string, first: boolean) => <div key={part + measure} className={`${CELL} flex-col items-end justify-center leading-tight ${first ? RULE : ""}`}>
    <span>{part}</span><span className="text-small font-normal text-fg-muted">{measure}{target && <span className="text-fg-faint"> {target}</span>}</span></div>;
  return (
    <div className={`${ROW} h-9 border-b border-line-strong bg-island-alt px-4 font-medium text-fg`}>
      <div className={CELL}>Line</div><div className={CELL}>Meets the targets?</div><div className={`${CELL} ${RULE}`}>Closest participant</div>
      {reading("Veto", "return", ret, true)}{reading("Veto", "DD", dd, false)}{reading("Holdout", "return", ret, true)}{reading("Holdout", "DD", dd, false)}
      {!narrow && <div className={`${CELL} ${RULE}`}><Tip content="The closest participant's annual return in each segment, oldest first; the dashed line is the return target">
        <span className="underline decoration-fg-ghost decoration-dotted underline-offset-4">By segment</span></Tip></div>}
      <div className={`${CELL} justify-end`}>Replays</div>
    </div>
  );
}

const TONE = { meets: "text-meets-fg", misses: "text-misses-fg", none: "text-fg-muted" } as const;
const word = (r: HistoryRow): readonly [string, string] => (!r.summary ? ["No verdict", "text-fail-fg"] : r.summary.meets_targets === true ? ["Meets", "text-meets-fg"]
  : r.summary.meets_targets === false ? ["Misses", "text-misses-fg"] : ["Undecided", "text-fg-muted"]);
const PART = { veto: "Veto", holdout: "Holdout" } as const;

/** One of the closest participant's readings as a whole cell: green where it holds, amber where it is short, the value
 *  then its gap (or "holds") on the cell's right edge; "not read" where the part has no such reading. */
function ReadingCell({ r, part, kind, first, why }: { r: Reading | null; part: Part; kind: "return" | "DD"; first: boolean; why: string | null }) {
  const slot = `${part}-${kind}`, edge = first ? RULE : "";
  if (!r) return <div className={`${CELL} justify-end gap-2 ${edge}`}><Tip content={why ? `${PART[part]} ${kind} not read · ${why}` : null}><span data-part={`${slot}-value`} className="text-fg-ghost">not read</span></Tip>
    <span data-part={`${slot}-gap`} aria-hidden className="w-10 shrink-0" /></div>;
  const words = r.ok === null ? null : `${PART[part]} ${kind} ${pctTo(r.value, 1)}: ${r.ok ? "holds" : `short of the target by ${points(r.gap!).replace(/^[+−]/, "")} pts`}`;
  return (
    <div className={`${CELL} justify-end gap-2 tabular-nums ${r.ok === null ? "" : r.ok ? "bg-meets/12" : "bg-misses/16"} ${edge}`}>
      <Tip content={words}><span data-part={`${slot}-value`} className={r.ok === false ? "text-misses-fg" : "text-fg"}>{pctTo(r.value, 1)}</span></Tip>
      <span data-part={`${slot}-gap`} aria-hidden className={`w-10 shrink-0 text-right text-small ${r.ok ? "text-meets-fg" : "text-misses-fg"}`}>{r.ok === null ? "" : r.ok ? "holds" : points(r.gap!)}</span>
      {words && <span className="sr-only">{words}</span>}
    </div>
  );
}

/** A part of the closest participant: its return and drawdown cells, or one note across both when it has neither. */
function PartCells({ row, line, part }: { row: HistoryRow; line: HistoryLine; part: Part }) {
  const { ret, dd } = partValues(row, line.targets, part);
  if (!ret && !dd) {
    const u = unjudged(row, part);
    return <div className={`${CELL} col-span-2 ${RULE}`}>{u.word === "invalid" ? <Badge fail>{PART[part]} invalid · {causeWord(u.causes)}</Badge>
      : <span className="text-fg-ghost">{PART[part]} {u.word === "not replayed yet" ? "not replayed" : u.word}</span>}</div>;
  }
  const why = partReading(row, line.targets, part).unread[0]?.why ?? null;  // it ran: only a short year says why one reading is missing
  return <><ReadingCell r={ret} part={part} kind="return" first why={why} /><ReadingCell r={dd} part={part} kind="DD" first={false} why={why} /></>;
}

/** A line's head row: its name and state, its answer over the verdicts counted, its closest participant over that one's
 *  verdict, that one's veto and holdout readings against the targets, the line of its returns over the segments and the
 *  line's replays. A click opens or closes the line. */
function Head({ line, cols, near, prefix, hidden, open, toggle }: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string; hidden: Hidden; open: boolean; toggle: () => void }) {
  const narrow = useNarrow(), c = verdictCounts(line), a = lineAnswer(line), t = line.targets, p = line.progress, [w, tone] = near ? word(near) : ["", ""];
  const waits = near?.summary?.meets_targets === null ? needWords(near.summary.missing) : [];
  return (
    <div role="button" {...activates(toggle)} aria-expanded={open} className={`${ROW} h-11 cursor-pointer px-4 outline-none hover:bg-row-hover focus-visible:bg-row-hover ${open ? "bg-island-alt" : ""}`}>
      <div className={`${CELL} gap-1.5`}>
        <span className="-mr-1.5 -ml-4 flex w-4 shrink-0 justify-center text-fg-muted"><Icon name={open ? "chevron-down" : "chevron-right"} size={12} /></span>
        <span className="flex flex-col leading-tight">
          <Tip content={line.image ? `Every segment is replayed on a corrected runtime image (${line.image.split("@").pop()?.slice(0, 19)}); the runs before the move are not read` : null}>
            <span data-part="line-name" className="text-ui font-semibold">{line.line}</span></Tip>
          <span data-part="line-state" className="text-small text-fg-faint">{line.closed ? "Closed" : "Closing"}</span></span>
      </div>
      <div className={`${CELL} flex-col items-start justify-center leading-tight`}><span data-part="answer-text" className={`font-semibold ${TONE[a.tone]}`}>{a.text}</span>
        <span data-part="answer-counts" className="text-small text-fg-faint tabular-nums"><span className="text-meets-fg">{c.meets}</span> meet · <span className="text-misses-fg">{c.misses}</span> {c.misses === 1 ? "miss" : "misses"} · <span className="text-fg-muted">{c.undecided}</span> undecided</span></div>
      {near ? <>
        <div className={`${CELL} ${RULE} flex-col items-start justify-center leading-tight`}>
          <Tip content={<div className="space-y-0.5"><p>{near.candidate ?? near.source_sha256}</p>{waits.length > 0 && <p>Waits on {waits.join(", ")}</p>}</div>}>
            <span data-part="closest-name" className="font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          <span data-part="closest-verdict" className={`text-small ${tone}`}>{w}</span></div>
        <PartCells row={near} line={line} part="veto" />
        <PartCells row={near} line={line} part="holdout" />
        {!narrow && <div className={`${CELL} ${RULE}`}><SegmentLine values={segmentReturns(near, cols)} target={t?.annual_return} /></div>}
      </> : <div className={`${CELL} ${RULE} ${narrow ? "col-span-5" : "col-span-6"}`}><span className="truncate text-fg-faint">{noClosest(line, hidden)}</span></div>}
      <div className={`${CELL} justify-end gap-2`}>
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
    <div className="col-span-full overflow-x-auto border-t border-line bg-island pb-4 [contain:inline-size]">
      <div className="sticky left-0 flex h-9 w-[calc(100cqw-18px)] items-center gap-3 px-4 whitespace-nowrap text-fg-faint">
        <span className="min-w-0 flex-1 truncate">{near ? <>closest <Tip content={near.candidate ?? near.source_sha256}><span className="font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          {" · "}{partWords(near, line, "veto")}{" · "}{partWords(near, line, "holdout")}{waits.length > 0 && ` · waits on ${waits.join(", ")}`}</>
          : t ? `${noClosest(line, hidden)} · targets return ≥ ${pctTarget(t.annual_return)}, DD ≤ ${pctTarget(t.max_drawdown)}` : "no targets set"}</span>
        <span className="shrink-0">{plural(line.participants, "participant")} · {plural(line.research_trials, "research trial")} · </span>
        <Tip content={<PriorTip line={line} />}><span className="shrink-0 underline decoration-fg-ghost decoration-dotted underline-offset-4">{n == null ? "holdout searches unknown" : `${n} holdout search${n === 1 ? "" : "es"}`}</span></Tip>
        <Tip content={left.length ? <LeftOut left={left} /> : null}><span className="shrink-0">· {line.without_economic_evidence === undefined ? "left out unknown" : `${left.length || "none"} left out`}</span></Tip>
        {hiddenWords(hidden) && !(!near && t && closest(line) !== null) && <Tip content={hiddenWords(hidden)}><span className="shrink-0">· {hidden.meets + hidden.misses + hidden.undecided} hidden</span></Tip>}
      </div>
      <div className="px-4"><LineTable line={line} cols={cols} groups={groups} prefix={prefix} near={near} metric={metric} shortDays={shortDays} picked={picked} /></div>
      {summary && <LineSummary text={summary} />}
    </div>
  );
}

/** One line of the page: its head row, and when open its body. */
export function LineRow(props: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string; groups: readonly Group[]; metric: Metric;
  shortDays: number; picked: Picked; hidden: { meets: number; misses: number; undecided: number }; summary: string | null | undefined; open: boolean; toggle: () => void }) {
  return (
    <div className={`${ROW} border-b border-line last:border-b-0`}>
      <Head line={props.line} cols={props.cols} near={props.near} prefix={props.prefix} hidden={props.hidden} open={props.open} toggle={props.toggle} />
      {props.open && <Body {...props} />}
    </div>
  );
}
