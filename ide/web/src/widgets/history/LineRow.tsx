import type { ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { priorTrials, type Metric } from "../../model/history";
import { closest, hiddenWords, lineAnswer, needWords, partReading, partValues, pctTarget, pctTo, points, segmentReturns, shortName, unjudged, type Column, type Group, type Reading } from "../../model/historyLine";
import { causeWord, verdictCounts, type Part } from "../../model/historyReading";
import { Icon } from "../../icons/Icon";
import { InsideFocusable, Tip } from "../../ui/Tip";
import { activates } from "../../ui/activates";
import { ReplayBar, SegmentLine } from "../ProgressMarks";
import { LineSummary, type Picked } from "./LinePanels";
import { LineTable } from "./LineTable";
import { Badge, LeftOut, PriorTip } from "./LineTips";
import { useNarrow } from "./narrow";

/** The line list's columns, shared by its head and every line's head row (each a subgrid of it): the line, its answer,
 *  the closest participant, that one's veto and holdout return and drawdown, the line of its returns over the segments
 *  (its chart's width; dropped in a narrow pane) and the replays (a bar as wide as its column). The answer, the closest one and the
 *  readings take their content's width and share the rest, so nothing is cut and no column is left empty. */
export const listColumns = (narrow: boolean): string =>
  ["max-content", "minmax(max-content,1fr)", "minmax(max-content,1fr)", "repeat(4,minmax(max-content,0.8fr))", ...(narrow ? [] : ["288px"]), "96px"].join(" ");

/** A head row's cell, the first on the row's inset; RULE opens a group of them (the closest one, its line). */
const CELL = "flex min-w-0 items-center px-2 whitespace-nowrap first:pl-0";
const RULE = "col-rule pl-3";
const ROW = "col-span-full grid grid-cols-subgrid";

/** The line list's column heads, raised; the targets in the reading heads when every line has the same. */
export function HeadColumns({ lines }: { lines: readonly HistoryLine[] }) {
  const narrow = useNarrow(), t = lines[0]?.targets;
  const same = !!t && lines.every((l) => l.targets?.annual_return === t.annual_return && l.targets?.max_drawdown === t.max_drawdown);
  const ret = same ? `≥${pctTarget(t.annual_return)}` : "", dd = same ? `≤${pctTarget(t.max_drawdown)}` : "";
  const reading = (head: string, target: string, first: boolean) => <div key={head} className={`${CELL} gap-1.5 ${first ? RULE : ""}`}>
    {head}{target && <span className="text-small font-normal text-fg-faint">{target}</span>}</div>;
  return (
    <div className={`${ROW} h-9 border-b border-line-strong bg-island-alt px-4 font-medium text-fg`}>
      <div className={CELL}>Line</div><div className={CELL}>Meets the targets?</div><div className={`${CELL} ${RULE}`}><Tip content="The closest participant: first by verdict, then by its gap to the targets"><span className="underline decoration-fg-ghost decoration-dotted underline-offset-4">Closest</span></Tip></div>
      {reading("Veto ret", ret, true)}{reading("Veto DD", dd, false)}{reading("Holdout ret", ret, true)}{reading("Holdout DD", dd, false)}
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

/** One of the closest participant's readings, from the cell's left edge: whether it holds leading in its colour, a
 *  cross and "miss" amber or a tick and "hold" green, the same icon box and word slot so they line up, over the value,
 *  muted ("at −3.4%"); the gap in points in the tip and the screen-reader sentence. Where the part has no such reading,
 *  what is missing over why. Two lines, like the answer and the closest one, so the column stays narrow. */
function ReadingCell({ r, part, kind, first, why }: { r: Reading | null; part: Part; kind: "return" | "DD"; first: boolean; why: string | null }) {
  const slot = `${part}-${kind}`, cell = `${CELL} flex-col items-start justify-center leading-tight tabular-nums ${first ? RULE : ""}`;
  if (!r) return <div className={cell}><span data-part={`${slot}-lead`} className="text-fg-muted">no {kind}</span>{why && <span className="text-fg-faint">{why}</span>}</div>;
  const words = r.ok === null ? null : `${PART[part]} ${kind} ${pctTo(r.value, 1)}: ${r.ok ? "holds" : `short of the target by ${points(r.gap!).replace(/^[+−]/, "")} pts`}`;
  return (
    <div className={cell}>
      {r.ok !== null && <Tip content={words}><span data-part={`${slot}-lead`} aria-hidden className={`flex items-center gap-1 font-semibold ${r.ok ? "text-meets-fg" : "text-misses-fg"}`}>
        <Icon name={r.ok ? "check" : "close"} size={12} />{r.ok ? "hold" : "miss"}</span></Tip>}
      <Tip content={words}><span data-part={`${slot}-value`} aria-hidden className={r.ok === null ? "text-fg" : "text-fg-muted"}>{r.ok === null ? "" : "at "}{pctTo(r.value, 1)}</span></Tip>
      {words && <span className="sr-only">{words}</span>}
    </div>
  );
}

/** The other participants whose run of this part is invalid, with its causes: the closest one's row says so when it has none to show. */
function invalidElsewhere(line: HistoryLine, near: HistoryRow, part: Part): { row: HistoryRow; causes: string[] }[] {
  return line.rows.filter((r) => r !== near).flatMap((r) => {
    const bad = r.cells.filter((c) => c.kind === part && c.status === "invalid" && !c.untradable);
    return bad.length ? [{ row: r, causes: bad.flatMap((c) => c.causes ?? []) }] : [];
  });
}

/** A part of the closest participant: its return and drawdown cells, or one note across both when it has neither. */
function PartCells({ row, line, part, prefix }: { row: HistoryRow; line: HistoryLine; part: Part; prefix: string }) {
  const { ret, dd } = partValues(row, line.targets, part);
  if (!ret && !dd) {
    const u = unjudged(row, part);
    const bad = u.word === "invalid" ? [] : invalidElsewhere(line, row, part);
    return <div className={`${CELL} col-span-2 ${RULE} gap-1.5`}>{u.word === "invalid" ? <Badge fail>{PART[part]} invalid · {causeWord(u.causes)}</Badge>
      : <><span className="text-fg-faint">{PART[part]} {u.word}</span>{bad.length > 0 && <Tip content={`Invalid ${part} runs of other participants: ${bad.map((r) => shortName(r.row, prefix)).join(", ")} · ${causeWord(bad.flatMap((r) => r.causes))}`}>
        <span data-part={`${part}-invalid-elsewhere`} className="text-fail-fg">· {bad.length} invalid</span></Tip>}</>}</div>;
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
    <div role="button" {...activates(toggle)} aria-expanded={open} className={`${ROW} h-11 cursor-pointer px-4 hover:bg-row-hover focus-visible:bg-row-hover focus-visible:-outline-offset-2 ${open ? "bg-island-alt" : ""}`}>
      <InsideFocusable.Provider value>
      <div className={`${CELL} gap-1.5`}>
        <span className="-mr-1.5 -ml-4 flex w-4 shrink-0 justify-center text-fg-muted"><Icon name={open ? "chevron-down" : "chevron-right"} size={12} /></span>
        <span className="flex flex-col leading-tight">
          <Tip content={line.image ? `Every segment is replayed on a corrected runtime image (${line.image.split("@").pop()?.slice(0, 19)}); the runs before the move are not read` : null}>
            <span data-part="line-name" className="font-semibold">{line.line}</span></Tip>
          <span data-part="line-state" className="text-fg-faint">{line.closed ? "Closed" : "Closing"}</span></span>
      </div>
      <div className={`${CELL} flex-col items-start justify-center leading-tight`}><span data-part="answer-text" className={`font-semibold ${TONE[a.tone]}`}>{a.text}</span>
        <span data-part="answer-counts" className="text-fg-faint tabular-nums"><span className="text-meets-fg">{c.meets}</span> meet · <span className="text-misses-fg">{c.misses}</span> {c.misses === 1 ? "miss" : "misses"} · <span className="text-fg-muted">{c.undecided}</span> undecided</span></div>
      {near ? <>
        <div className={`${CELL} ${RULE} flex-col items-start justify-center leading-tight`}>
          <Tip content={<div className="space-y-0.5"><p>{near.candidate ?? near.source_sha256}</p>{waits.length > 0 && <p>Waits on {waits.join(", ")}</p>}</div>}>
            <span data-part="closest-name" className="font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          <span data-part="closest-verdict" className={tone}>{w}</span></div>
        <PartCells row={near} line={line} part="veto" prefix={prefix} />
        <PartCells row={near} line={line} part="holdout" prefix={prefix} />
        {!narrow && <div className={`${CELL} ${RULE}`}><SegmentLine values={segmentReturns(near, cols)} target={t?.annual_return} width={264} /></div>}
      </> : <div className={`${CELL} ${RULE} ${narrow ? "col-span-5" : "col-span-6"}`}><span className="truncate text-fg-faint">{noClosest(line, hidden)}</span></div>}
      <div className={`${CELL} justify-end gap-2`}>
        {p ? (() => { const said = `${p.with_run} of ${p.segments} replayed · ${p.invalid} invalid`;
          return <Tip content={said}><span className="flex h-full w-full items-center"><ReplayBar valid={p.with_run - p.invalid} invalid={p.invalid} total={p.segments} label={said} slot="replayed-bar" /></span></Tip>; })()
          : <span className="text-fg-ghost">–</span>}
      </div>
      </InsideFocusable.Provider>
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
