import type { ReactNode } from "react";
import { MISSING, pct } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { cause, CAUSES_SAID, combinedTip, vetoTip } from "../../model/history";
import { meter, needWords, pctTarget, pctTo, points, unjudged, verdictNote } from "../../model/historyLine";
import { causeWord, shortfalls, shortfallWords, type Part } from "../../model/historyReading";
import { Tip } from "../../ui/Tip";
import { Badge, PriorTip } from "./LineTips";

/** The table's column groups as vertical zones, each tinted from its head to its last row and opened by a rule: the
 *  veto years, the holdout, the segments. A zone's head is the stronger tint of its body. */
export const ZONE = { veto: "bg-fg/4", holdout: "bg-link/6", segments: "" } as const;
export const ZONE_HEAD = { participant: "bg-island-alt", veto: "bg-fg/8", holdout: "bg-link/12", segments: "bg-island-alt" } as const;
export const OPENS = "border-l border-line-strong";
const ONE = "block truncate";

/** The participant's name without the line's prefix, the closest in bold; the full name in the tip. */
export function NameCell({ row, name, near }: { row: HistoryRow; name: string; near: boolean }) {
  return (
    <th scope="row" className={`px-2 text-left ${near ? "font-semibold text-fg" : "font-normal"}`}>
      <Tip content={<div className="space-y-0.5"><p>{row.candidate ?? row.source_sha256}</p><p>Research run {row.run} · source {row.source_sha256.slice(0, 12)}</p>
        <p>{CAUSES_SAID[cause(row)][1]}</p>{near && <p>The closest participant: first by verdict, then by its gap to the targets</p>}</div>}>
        <span className={ONE}>{name}</span></Tip>
    </th>
  );
}

/** The combined verdict's word in its tone, then the parts it read or fell short on; what an undecided one waits on is
 *  in the tip, with each shortfall. */
export function VerdictCell({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary, short = shortfalls(row, line.targets);
  const [word, tone] = !s ? ["No verdict", "text-fail-fg"] : s.meets_targets === true ? ["Meets", "text-meets-fg"] : s.meets_targets === false ? ["Misses", "text-misses-fg"] : ["Undecided", "text-fg-muted"];
  const why = !s ? "The control replay differs from the research run: no verdict"
    : <div className="space-y-0.5">{short.map((f) => <p key={`${f.part}${f.measure}`}>{shortfallWords(f)}</p>)}
        {s.meets_targets === null && <p>Waits on {verdictNote(row) || MISSING}</p>}<p>{combinedTip(s)}</p></div>;
  const note = s?.meets_targets === null ? "" : verdictNote(row);
  return (
    <td className="px-2">
      <Tip content={why}><span className="flex min-w-0 flex-col leading-tight"><span data-part="verdict-word" className={`font-medium ${tone}`}>{word}</span>{note && <span data-part="verdict-note" className="truncate text-small text-fg-faint">{note}</span>}</span></Tip>
    </td>
  );
}

/** A reading with its key: the key muted on the cell's left edge, the value on its right edge. */
function Kv({ k, slot, children }: { k: string; slot: string; children: ReactNode }) {
  return <span className="flex items-baseline justify-between gap-2"><span data-part={`${slot}-key`} className="shrink-0 text-small text-fg-faint">{k}</span>
    <span data-part={`${slot}-value`} className="min-w-0 truncate text-right">{children}</span></span>;
}

/** A reading against its target as a whole cell: green when it holds, amber when it is short, its gap in points in the
 *  tip above what the zone's tip says. */
function ReadingCell({ k, value, target, kind, tip, opens, zone }: {
  k: string; value: number | null | undefined; target: number | null | undefined; kind: "return" | "DD"; tip: ReactNode; opens: boolean; zone: string;
}) {
  if (value == null) return <td className={td(zone, opens)}><Kv k={k} slot={kind}><span className="text-fg-ghost">{MISSING}</span></Kv></td>;
  const ok = target == null ? null : meter(value, target, kind).ok;
  const gap = target == null ? null : `${k} ${pctTo(value, 1)}: ${ok ? "holds" : "short of"} the ${kind === "return" ? "≥" : "≤"} ${pctTarget(target)} target by ${points(value - target).replace(/^[+−]/, "")} pts`;
  return (
    <td className={td(ok === null ? zone : ok ? "bg-meets/12" : "bg-misses/16", opens, "", ok === null ? undefined : "border-island")}>
      <Tip content={<div className="space-y-0.5">{gap && <p className={ok ? "text-meets-fg" : "text-misses-fg"}>{gap}</p>}{tip}</div>}>
        <span className="block"><Kv k={k} slot={kind}><span className={ok === false ? "text-misses-fg" : "text-fg"}>{pctTo(value, 1)}</span></Kv></span></Tip>
    </td>
  );
}

/** A part not judged, on one line from the zone's left edge: an invalid run as one chip with its cause, or why in muted words. */
function NotJudged({ row, part }: { row: HistoryRow; part: Part }) {
  const u = unjudged(row, part);
  if (u.word === "invalid") return <Badge fail>Invalid · {causeWord(u.causes)}</Badge>;
  if (u.word === "not replayed yet") return <span className={`${ONE} text-fg-ghost`}>Not replayed</span>;
  return <span className={`${ONE} text-fg-faint`}>{u.word === "not run yet" ? "Not run yet" : `Not judged · ${u.word}`}</span>;
}

// A cell that does not open its zone keeps a 2px seam on its left, the page's colour between two tinted cells and clear
// otherwise, so every cell of a column starts at the same x.
const td = (zone: string, opens: boolean, extra = "", seam = "border-transparent") => `px-2 ${zone} ${opens ? OPENS : `border-l-2 ${seam}`} ${extra}`;

/** The veto years' zone: their median return and worst drawdown against the targets, or why they are not judged, then
 *  the whole, profitable and meeting years and the worst whole year. */
export function VetoCells({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary, t = line.targets, z = ZONE.veto;
  if (!s) return <><td colSpan={2} className={td(z, true, "text-fg-ghost")}>{MISSING}</td><td className={td(z, false)} /></>;
  const v = s.veto, tip = vetoTip(s), years = needWords((s.missing ?? []).filter((m) => m.startsWith("veto ")));
  const read = v.median_annual_return != null || v.worst_mark_max_drawdown != null;
  const worstShort = t?.annual_return != null && v.worst_annual_return != null && v.worst_annual_return < t.annual_return;
  return <>
    {read ? <>
      <ReadingCell k="Median" value={v.median_annual_return} target={t?.annual_return} kind="return" tip={tip} opens zone={z} />
      <ReadingCell k="Worst DD" value={v.worst_mark_max_drawdown} target={t?.max_drawdown} kind="DD" tip={tip} opens={false} zone={z} /></>
      : <td colSpan={2} className={td(z, true)}><Tip content={years.length ? `${tip} (${years.join(", ")})` : tip}><span className="block"><NotJudged row={row} part="veto" /></span></Tip></td>}
    <td className={td(z, false, "tabular-nums")}>
      <Tip content={`Whole veto years ${v.whole_years} · profitable ${v.profitable_years} · meeting both targets ${v.years_meeting_targets ?? MISSING}; the worst whole year's annual return ${pctTo(v.worst_annual_return, 1)}`}>
        <span className="flex items-baseline"><span data-part="years-key" className="shrink-0 text-small text-fg-faint">Years</span>
          <span data-part="years-counts" className="w-10 shrink-0 text-right">{v.whole_years}<span className="text-fg-ghost">/</span>{v.profitable_years}<span className="text-fg-ghost">/</span>{v.years_meeting_targets ?? MISSING}</span>
          <span data-part="worst-key" className="ml-auto shrink-0 pl-2 text-small text-fg-faint">worst</span>
          <span data-part="worst-value" className={`w-12 shrink-0 text-right ${worstShort ? "text-misses-fg" : "text-fg"}`}>{pctTo(v.worst_annual_return, 1)}</span></span></Tip></td>
  </>;
}

/** The holdout's zone: its return and drawdown against the targets, then its Sharpe deflated at the line's participant
 *  count (with the earlier searches of the holdout added as trials in the tip); not judged, one note across the zone. */
export function HoldoutCells({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary, t = line.targets, z = ZONE.holdout;
  if (!s) return <td colSpan={3} className={td(z, true, "text-fg-ghost")}>{MISSING}</td>;
  const h = s.holdout, tip = <PriorTip line={line} lead={`Holdout ${pct(h.annual_return)} a year, drawdown ${pct(h.mark_max_drawdown)}`} />;
  if (h.annual_return == null && h.deflated_sharpe == null) return <td colSpan={3} className={td(z, true)}><Tip content={tip}><span className="block"><NotJudged row={row} part="holdout" /></span></Tip></td>;
  return <>
    {h.annual_return != null ? <>
      <ReadingCell k="Return" value={h.annual_return} target={t?.annual_return} kind="return" tip={tip} opens zone={z} />
      <ReadingCell k="DD" value={h.mark_max_drawdown} target={t?.max_drawdown} kind="DD" tip={tip} opens={false} zone={z} /></>
      : <td colSpan={2} className={td(z, true)}><Tip content={tip}><span className="block"><NotJudged row={row} part="holdout" /></span></Tip></td>}
    <td className={td(z, false, "tabular-nums")}><Dsr row={row} line={line} /></td>
  </>;
}

function Dsr({ row, line }: { row: HistoryRow; line: HistoryLine }): ReactNode {
  const dsr = row.summary?.holdout.deflated_sharpe, prior = row.summary?.holdout.deflated_sharpe_with_prior_trials, withPrior = line.discount?.trials_with_prior;
  if (dsr == null) return null;
  return <Tip content={<PriorTip line={line} lead={`The holdout's deflated Sharpe with ${line.participants} participants as the trials: the probability its Sharpe beats the best of that many by luck${prior == null || withPrior == null ? "" : `; ${prior.toFixed(2)} with the ${withPrior} trials that include the earlier searches below`}`} />}>
    <span className="block"><Kv k="DSR" slot="dsr"><span className="text-fg-muted">{dsr.toFixed(2)}</span></Kv></span></Tip>;
}
