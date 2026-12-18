import type { ReactNode } from "react";
import { MISSING, pct } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { cause, CAUSES_SAID, combinedTip, vetoTip } from "../../model/history";
import { needWords, pctTo, unjudged, verdictNote } from "../../model/historyLine";
import { causeWord, shortfalls, shortfallWords, type Part } from "../../model/historyReading";
import { NearMark } from "../../ui/HistoryTile";
import { Tip } from "../../ui/Tip";
import { PriorTip } from "./LineHeader";
import { Meter } from "./Meter";
import { useNarrow } from "./narrow";

/** The participant and verdict columns' pinned classes: they stay while the segment tiles scroll under them. */
export const PIN_NAME = "sticky left-0 bg-island";
export const pinVerdict = (narrow: boolean) => `sticky ${narrow ? "left-[160px]" : "left-[208px]"} border-l border-line bg-island shadow-pinned-left`;
const LINES = "block truncate";

/** A cell of two lines, the second small and faint, neither wrapping. */
const Two = ({ top, sub, className = "" }: { top: ReactNode; sub?: ReactNode; className?: string }) =>
  <><span className={`${LINES} ${className}`}>{top}</span>{sub != null && <span className={`${LINES} text-small text-fg-faint`}>{sub}</span>}</>;

/** The participant's name without the line's prefix, the closest marked on its left edge; the full name in the tip. */
export function NameCell({ row, name, near }: { row: HistoryRow; name: string; near: boolean }) {
  return (
    <th scope="row" className={`${PIN_NAME} z-10 px-3 text-left ${near ? "font-semibold" : "font-normal"}`}>
      {near && <NearMark className="absolute inset-y-0 left-0" />}
      <Tip content={<div className="space-y-0.5"><p>{row.candidate ?? row.source_sha256}</p><p>Research run {row.run} · source {row.source_sha256.slice(0, 12)}</p>
        <p>{CAUSES_SAID[cause(row)][1]}</p>{near && <p>The closest participant: first by verdict, then by its gap to the targets</p>}</div>}>
        <span className={LINES}>{name}</span></Tip>
    </th>
  );
}

/** The combined verdict's word, and under it the parts short or what it waits on. */
export function VerdictCell({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const narrow = useNarrow(), s = row.summary, short = shortfalls(row, line.targets);
  const [word, tone] = !s ? ["No verdict", "text-fail-fg"] : s.meets_targets === true ? ["Meets", "text-meets-fg"] : s.meets_targets === false ? ["Misses", "text-misses-fg"] : ["Undecided", "text-fg-muted"];
  const why = !s ? "The control replay differs from the research run: no verdict"
    : short.length ? <div className="space-y-0.5">{short.map((f) => <p key={`${f.part}${f.measure}`}>{shortfallWords(f)}</p>)}{s.meets_targets === null && <p>{combinedTip(s)}</p>}</div> : combinedTip(s);
  return (
    <td className={`${pinVerdict(narrow)} z-10 px-3`}>
      <Tip content={why}><span className="block"><Two top={word} sub={verdictNote(row) || MISSING} className={`font-semibold ${tone}`} /></span></Tip>
    </td>
  );
}

/** A part not judged: "Not judged" over why (the run invalid and its cause, not run yet). */
function NotJudged({ row, part, tip }: { row: HistoryRow; part: Part; tip: ReactNode }) {
  const u = unjudged(row, part);
  if (u.word === "not replayed yet") return <Tip content={tip}><span className={`${LINES} text-fg-ghost`}>not replayed</span></Tip>;
  const sub = u.word === "invalid" ? `invalid · ${causeWord(u.causes)}` : u.word === "not run yet" ? "registered, not run yet" : u.word;
  return <Tip content={tip}><span className="block"><Two top="Not judged" sub={sub} className="text-fg-faint" /></span></Tip>;
}

/** The veto years against the targets: their median return and worst drawdown as meters, or why they are not judged. */
export function VetoMeters({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary, t = line.targets;
  if (!s) return <td className="border-l border-line-strong px-3 text-fg-ghost">{MISSING}</td>;
  const v = s.veto, tip = vetoTip(s);
  if (v.median_annual_return == null && v.worst_mark_max_drawdown == null) {
    const years = needWords((s.missing ?? []).filter((m) => m.startsWith("veto ")));
    return <td className="border-l border-line-strong px-3"><NotJudged row={row} part="veto" tip={years.length ? `${tip} (${years.join(", ")})` : tip} /></td>;
  }
  return (
    <td className="border-l border-line-strong px-3"><Tip content={tip}><span className="block">
      <Meter value={v.median_annual_return} target={t?.annual_return} kind="return" />
      <Meter value={v.worst_mark_max_drawdown} target={t?.max_drawdown} kind="DD" /></span></Tip></td>
  );
}

/** The veto years counted: whole, profitable and meeting both targets, then the worst year's return. */
export function YearsCell({ row }: { row: HistoryRow }) {
  const v = row.summary?.veto;
  if (!v) return <td className="px-3" />;
  return (
    <td className="px-3"><Tip content="Whole veto years · profitable ones · ones meeting both targets; then the worst whole year's annual return">
      <span className="block"><Two top={`${v.whole_years} · ${v.profitable_years} · ${v.years_meeting_targets ?? MISSING}`} sub={`worst ${pctTo(v.worst_annual_return, 1)}`} /></span></Tip></td>
  );
}

/** The holdout against the targets: its return and drawdown as meters, or why it is not judged. */
export function HoldoutMeters({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary, t = line.targets;
  if (!s) return <td className="px-3 text-fg-ghost">{MISSING}</td>;
  const h = s.holdout, tip = <PriorTip line={line} lead={`Holdout ${pct(h.annual_return)} a year, drawdown ${pct(h.mark_max_drawdown)}`} />;
  if (h.annual_return == null) return <td className="px-3"><NotJudged row={row} part="holdout" tip={tip} /></td>;
  return (
    <td className="px-3"><Tip content={tip}><span className="block">
      <Meter value={h.annual_return} target={t?.annual_return} kind="return" />
      <Meter value={h.mark_max_drawdown} target={t?.max_drawdown} kind="DD" /></span></Tip></td>
  );
}

/** The holdout's Sharpe deflated at the line's participant count, and under it with the line's earlier searches of the
 *  holdout added as trials. */
export function DsrCell({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const dsr = row.summary?.holdout.deflated_sharpe, prior = row.summary?.holdout.deflated_sharpe_with_prior_trials, withPrior = line.discount?.trials_with_prior;
  if (dsr == null) return <td className="px-3" />;
  return (
    <td className="px-3 text-fg-muted">
      <Tip content={<PriorTip line={line} lead={`The holdout's deflated Sharpe with ${line.participants} participants as the trials: the probability its Sharpe beats the best of that many by luck${prior == null || withPrior == null ? "" : `; ${prior.toFixed(2)} with the ${withPrior} trials that include the earlier searches below`}`} />}>
        <span className="block"><Two top={dsr.toFixed(2)} sub={prior == null ? undefined : prior.toFixed(2)} /></span></Tip>
    </td>
  );
}
