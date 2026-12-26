import type { ReactNode } from "react";
import { plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { priorTrials, type Metric } from "../../model/history";
import { hiddenWords, invalidElsewhere, leading, lineAnswer, needWords, partGate, partReading, partReadings, pctTo, segmentReturns, shortName, unjudged, type Column, type Gate, type Group, type Hidden, type Texts } from "../../model/historyLine";
import { causeWord, failures, verdictCounts, type Part } from "../../model/historyReading";
import { Icon } from "../../icons/Icon";
import { InsideFocusable, Tip } from "../../ui/Tip";
import { activates } from "../../ui/activates";
import { ReplayBar, SegmentLine } from "../ProgressMarks";
import { LineSummary, type Picked } from "./LinePanels";
import { LineTable } from "./LineTable";
import { Badge, LeftOut, PriorTip } from "./LineTips";
import { useNarrow } from "./narrow";

/** The line list's columns, shared by its head and every line's head row (each a subgrid of it): the line, its answer,
 *  the leading participant, that one's veto and holdout gate and drawdown, the line of its returns over the segments
 *  (its chart's width; dropped in a narrow pane) and the replays (a bar as wide as its column). The answer, the leading one and the
 *  readings take their content's width and share the rest, so nothing is cut and no column is left empty. */
export const listColumns = (narrow: boolean): string =>
  ["max-content", "minmax(max-content,1fr)", "minmax(max-content,1fr)", "repeat(4,minmax(max-content,0.8fr))", ...(narrow ? [] : ["288px"]), "96px"].join(" ");

/** A head row's cell, the first on the row's inset; RULE opens a group of them (the leading one, its line). */
export const CELL = "flex min-w-0 items-center px-2 whitespace-nowrap first:pl-0";
export const RULE = "col-rule pl-3";
/** A part's drawdown, the last of its two columns, on the right edge its gate mirrors on the left. */
export const ENDS = "justify-end pr-3";
export const ROW = "col-span-full grid grid-cols-subgrid";

/** The line list's column heads, raised; each gate's rule in its head. */
export function HeadColumns() {
  const narrow = useNarrow();
  const reading = (head: string, rule: string, first: boolean) => <div key={head} className={`${CELL} gap-1.5 ${first ? RULE : ENDS}`}>
    {head}{rule && <span className="text-small font-normal text-fg-faint">{rule}</span>}</div>;
  return (
    <div className={`${ROW} h-9 border-b border-line-strong bg-island-alt px-4 font-medium text-fg`}>
      <div className={CELL}>Line</div><div className={CELL}>Passes the closing rule?</div><div className={`${CELL} ${RULE}`}><Tip content="The leading participant: first by verdict, then by its holdout deflated Sharpe"><span className="underline decoration-fg-ghost decoration-dotted underline-offset-4">Leading</span></Tip></div>
      {reading("Veto", "years ≥ 0", true)}{reading("Veto DD", "", false)}{reading("Holdout", "DSR ≥ 0.50", true)}{reading("Holdout DD", "", false)}
      {!narrow && <div className={`${CELL} ${RULE}`}><Tip content="The leading participant's annual return in each segment, oldest first, a reading only">
        <span className="underline decoration-fg-ghost decoration-dotted underline-offset-4">By segment</span></Tip></div>}
      <div className={`${CELL} justify-end`}>Replays</div>
    </div>
  );
}

const TONE = { meets: "text-meets-fg", misses: "text-misses-fg" } as const;
const word = (r: HistoryRow): readonly [string, string] => (!r.summary ? ["No verdict", "text-fail-fg"] : r.summary.passes === true ? ["Passes", "text-meets-fg"]
  : r.summary.passes === false ? ["Fails", "text-misses-fg"] : ["Undecided", "text-fg-muted"]);
const PART = { veto: "Veto", holdout: "Holdout" } as const;

/** The leading participant's gate of a part, from the cell's left edge: its verdict leading in its colour, a cross
 *  and "fail" amber or a tick and "pass" green, the same icon box and word slot so they line up, over the gate's
 *  value, muted ("worst yr −3.4%", "DSR 0.62"); undecided, the value alone. Where the part has no such value, why. */
function GateCell({ g, part, why }: { g: Gate; part: Part; why: string | null }) {
  const slot = `${part}-gate`, cell = `${CELL} ${RULE} flex-col items-start justify-center leading-tight tabular-nums`;
  const text = g.value == null ? null : part === "veto" ? `worst yr ${pctTo(g.value, 1)}` : `DSR ${g.value.toFixed(2)}`;
  const words = g.ok === null ? null : `${PART[part]} ${g.ok ? "passes" : "fails"}${text ? `: ${text}` : ""}`;
  return (
    <div className={cell}>
      {g.ok !== null && <Tip content={words}><span data-part={`${slot}-lead`} aria-hidden className={`flex items-center gap-1 font-semibold ${g.ok ? "text-meets-fg" : "text-misses-fg"}`}>
        <Icon name={g.ok ? "check" : "close"} size={12} />{g.ok ? "pass" : "fail"}</span></Tip>}
      {text ? <span data-part={`${slot}-value`} aria-hidden className={g.ok === null ? "text-fg" : "text-fg-muted"}>{text}</span>
        : why && <span className="text-fg-faint">{why}</span>}
      {words && <span className="sr-only">{words}</span>}
    </div>
  );
}

/** A part of the leading participant: its gate and drawdown cells, or one note across both when it has neither. */
function PartCells({ row, line, part, prefix }: { row: HistoryRow; line: HistoryLine; part: Part; prefix: string }) {
  const g = partGate(row, part), { dd } = partReadings(row, part);
  if (!g || (g.value == null && dd == null && g.ok === null)) {
    const u = unjudged(row, part);
    const bad = u.word === "invalid" ? [] : invalidElsewhere(line, row, part);
    return <div className={`${CELL} col-span-2 ${RULE} gap-1.5`}>{u.word === "invalid" ? <Badge fail>{PART[part]} invalid · {causeWord(u.causes)}</Badge>
      : <><span className="text-fg-faint">{PART[part]} {u.word}</span>{bad.length > 0 && <Tip content={`Invalid ${part} runs of other participants: ${bad.map((r) => shortName(r.row, prefix)).join(", ")} · ${[...new Set(bad.flatMap((r) => r.causes))].join(" + ")}`}>
        <span data-part={`${part}-invalid-elsewhere`} className="text-fail-fg">· {bad.length} invalid</span></Tip>}</>}</div>;
  }
  return <><GateCell g={g} part={part} why={partReading(row, part).why} />
    <div className={`${CELL} ${ENDS} tabular-nums`}><span data-part={`${part}-DD-value`} className="text-fg">{pctTo(dd, 1)}</span></div></>;
}

/** A line's head row: its name and state (a line opened before the closing rule said a re-read), its answer over the
 *  verdicts counted, its leading participant over that one's verdict, that one's veto and holdout gates and drawdowns,
 *  the line of its returns over the segments and the line's replays. A click opens or closes the line. */
function Head({ line, cols, near, prefix, hidden, open, toggle }: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string; hidden: Hidden; open: boolean; toggle: () => void }) {
  const narrow = useNarrow(), c = verdictCounts(line), a = lineAnswer(line), p = line.progress, [w, tone] = near ? word(near) : ["", ""];
  const waits = near?.summary?.passes === null ? needWords(near.summary.missing) : [];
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
        <span data-part="answer-counts" className="text-fg-faint tabular-nums"><span className="text-meets-fg">{c.passes}</span> pass · <span className="text-misses-fg">{c.fails}</span> fail · <span className="text-fg-muted">{c.undecided}</span> undecided</span></div>
      {near ? <>
        <div className={`${CELL} ${RULE} flex-col items-start justify-center leading-tight`}>
          <Tip content={<div className="space-y-0.5"><p>{near.candidate ?? near.source_sha256}</p>{developmentFailure(near) && <p>{developmentFailure(near)}</p>}{waits.length > 0 && <p>Waits on {waits.join(", ")}</p>}</div>}>
            <span data-part="leading-name" className="font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          <span data-part="leading-verdict" className={tone}>{w}</span></div>
        <PartCells row={near} line={line} part="veto" prefix={prefix} />
        <PartCells row={near} line={line} part="holdout" prefix={prefix} />
        {!narrow && <div className={`${CELL} ${RULE}`}><SegmentLine values={segmentReturns(near, cols)} width={264} /></div>}
      </> : <div className={`${CELL} ${RULE} ${narrow ? "col-span-5" : "col-span-6"}`}><span className="truncate text-fg-faint">{noLeading(line, hidden)}</span></div>}
      <div className={`${CELL} justify-end gap-2`}>
        {p ? (() => { const said = `${p.with_run} of ${p.segments} replayed · ${p.invalid} invalid${p.not_run ? ` · ${p.not_run} not run, their holdout failed` : ""}`;
          return <Tip content={said}><span className="flex h-full w-full items-center"><ReplayBar valid={p.with_run - p.invalid} invalid={p.invalid} total={p.segments} label={said} slot="replayed-bar" /></span></Tip>; })()
          : <span className="text-fg-ghost">–</span>}
      </div>
      </InsideFocusable.Provider>
    </div>
  );
}

/** Why a line has no leading participant: its read rows all hidden by the page's filters, or none read. */
function noLeading(line: HistoryLine, hidden: Hidden): string {
  if (leading(line) !== null) return `Every participant read is hidden · ${hiddenWords(hidden)}`;
  return "No readings yet · the leading participant shows once a veto or holdout part is read";
}

/** The leading participant's part in words: what it fails on, that it passes, or why it is not judged. */
function partWords(row: HistoryRow, part: Part): ReactNode {
  const r = partReading(row, part), name = part === "veto" ? "veto years" : "holdout";
  if (r.fails.length) return r.fails.map((f) => <span key={f.part} className="text-misses-fg">{f.words}</span>);
  if (r.passes) return <span>{name} <span className="text-meets-fg">{part === "veto" ? "pass" : "passes"}</span>{r.why && ` (${r.why}: nothing judged)`}</span>;
  return <span>{name} not judged{r.why ? ` · ${r.why}` : ""}</span>;
}

/** The leading participant's failed development gate in words, which neither part's words say. */
const developmentFailure = (row: HistoryRow): string | null => failures(row).find((f) => f.part === "development")?.words ?? null;

/** An opened line's box, and its line of counts as wide as the page. */
export const BODY = "col-span-full border-t border-line bg-island pb-4 [contain:inline-size]";
export const COUNTS = "sticky left-0 flex h-9 w-[calc(100cqw-18px)] items-center gap-3 px-4 whitespace-nowrap text-fg-faint";
/** An opened line: a line on its leading participant and its counts, its closing summary folded, then its table. */
function Body({ line, cols, texts, near, prefix, groups, metric, shortDays, picked, hidden, summary }: {
  line: HistoryLine; cols: readonly Column[]; texts: Texts; near: HistoryRow | null; prefix: string; groups: readonly Group[]; metric: Metric; shortDays: number;
  picked: Picked; hidden: Hidden; summary: string | null | undefined;
}) {
  const left = line.without_economic_evidence ?? [], n = priorTrials(line);
  const waits = near?.summary && near.summary.passes === null ? needWords(near.summary.missing) : [];
  return (
    <div className={BODY}>
      <div className={COUNTS}>
        <span className="min-w-0 flex-1 truncate">{near ? <>leading <Tip content={near.candidate ?? near.source_sha256}><span className="font-medium text-fg">{shortName(near, prefix)}</span></Tip>
          {developmentFailure(near) && <>{" · "}<span className="text-misses-fg">{developmentFailure(near)}</span></>}{" · "}{partWords(near, "veto")}{" · "}{partWords(near, "holdout")}{waits.length > 0 && ` · waits on ${waits.join(", ")}`}</>
          : noLeading(line, hidden)}</span>
        <span className="shrink-0">{plural(line.participants, "participant")} · {plural(line.research_trials, "research trial")} · </span>
        <Tip content={<PriorTip line={line} />}><span className="shrink-0 underline decoration-fg-ghost decoration-dotted underline-offset-4">{n == null ? "holdout searches unknown" : `${n} holdout search${n === 1 ? "" : "es"}`}</span></Tip>
        <Tip content={left.length ? <LeftOut left={left} /> : null}><span className="shrink-0">· {line.without_economic_evidence === undefined ? "left out unknown" : `${left.length || "none"} left out`}</span></Tip>
        {hiddenWords(hidden) && !(!near && leading(line) !== null) && <Tip content={hiddenWords(hidden)}><span className="shrink-0">· {hidden.passes + hidden.fails + hidden.undecided} hidden</span></Tip>}
      </div>
      {summary && <LineSummary text={summary} />}
      <LineTable line={line} cols={cols} texts={texts} groups={groups} prefix={prefix} near={near} metric={metric} shortDays={shortDays} picked={picked} />
    </div>
  );
}

/** One line of the page: its head row, and when open its body. */
export function LineRow(props: { line: HistoryLine; cols: readonly Column[]; texts: Texts; near: HistoryRow | null; prefix: string; groups: readonly Group[]; metric: Metric;
  shortDays: number; picked: Picked; hidden: Hidden; summary: string | null | undefined; open: boolean; toggle: () => void }) {
  return (
    <div className={`${ROW} border-b border-line last:border-b-0`}>
      <Head line={props.line} cols={props.cols} near={props.near} prefix={props.prefix} hidden={props.hidden} open={props.open} toggle={props.toggle} />
      {props.open && <Body {...props} />}
    </div>
  );
}
