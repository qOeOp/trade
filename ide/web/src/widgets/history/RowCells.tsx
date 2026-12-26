import type { ReactNode } from "react";
import { MISSING } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { cause, CAUSES_SAID, combinedTip, NOT_RUN, vetoNotRun, vetoTip } from "../../model/history";
import { needWords, pctTo, unjudged, verdictNote } from "../../model/historyLine";
import { causeWord, failures, HOLDOUT_GATE, type Part } from "../../model/historyReading";
import { Tip } from "../../ui/Tip";
import { Badge, PriorTip } from "./LineTips";

/** The table's column groups as vertical zones, each tinted from its head to its last row and opened by a rule: the
 *  veto years, the holdout, the segments. A tinted zone's head is the stronger tint of its body. The tint of a cell that stays
 *  in place (theme/base.css) lies over the island's own fill, so the segments pass under it unseen. */
const ZONE = { veto: "tint-veto", holdout: "tint-holdout" } as const;
export const ZONE_HEAD = { participant: "", veto: "tint-veto-head", holdout: "tint-holdout-head" } as const;
/** The columns that stay in place, by index, each at the width of those before it (LineTable sets --pin-N). */
export const PIN = ["tinted pin left-(--pin-0)", "tinted pin left-(--pin-1)", "tinted pin left-(--pin-2)", "tinted pin left-(--pin-3)", "tinted pin left-(--pin-4)", "tinted pin left-(--pin-5)", "tinted pin left-(--pin-6)", "tinted pin left-(--pin-7)"] as const;
type At = 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7;
export const OPENS = "border-l border-line-strong";
const GATE = { meets: "tint-meets", misses: "tint-misses" } as const;
/** The rule after the last column that stays, which the segments scroll away from. */
export const CLOSES = "border-r border-r-line-strong";
const ONE = "block whitespace-nowrap";

/** The participant's name without the line's prefix, the leading one in bold; the full name in the tip. */
export function NameCell({ row, name, near }: { row: HistoryRow; name: string; near: boolean }) {
  return (
    <th scope="row" className={`${PIN[0]} px-2 text-left ${near ? "font-semibold text-fg" : "font-normal"}`}>
      <Tip content={<div className="space-y-0.5"><p>{row.candidate ?? row.source_sha256}</p><p>Research run {row.run} · source {row.source_sha256.slice(0, 12)}</p>
        <p>{CAUSES_SAID[cause(row)][1]}</p>{near && <p>The leading participant: first by verdict, then by its holdout deflated Sharpe</p>}</div>}>
        <span className={ONE}>{name}</span></Tip>
    </th>
  );
}

/** The combined verdict's word in its tone, then the parts it read or fails on; what an undecided one waits on is
 *  in the tip, with each failure. */
export function VerdictCell({ row }: { row: HistoryRow }) {
  const s = row.summary, fails = failures(row);
  const [word, tone] = !s ? ["No verdict", "text-fail-fg"] : s.passes === true ? ["Passes", "text-meets-fg"] : s.passes === false ? ["Fails", "text-misses-fg"] : ["Undecided", "text-fg-muted"];
  const why = !s ? "The control replay differs from the research run: no verdict"
    : <div className="space-y-0.5">{fails.map((f) => <p key={f.part}>{f.words}</p>)}
        {s.passes === null && <p>Waits on {verdictNote(row) || MISSING}</p>}<p>{combinedTip(s, (row.not_run ?? []).some((l) => l !== "forward"))}</p></div>;
  const note = s?.passes === null ? "" : verdictNote(row);
  return (
    <td className={`${PIN[1]} px-2`}>
      <Tip content={why}><span className="flex min-w-0 flex-col leading-tight"><span data-part="verdict-word" className={`font-medium ${tone}`}>{word}</span>{note && <span data-part="verdict-note" className="whitespace-nowrap text-small text-fg-faint">{note}</span>}</span></Tip>
    </td>
  );
}

/** A reading with its key: the key muted on the cell's left edge, the value on its right edge. */
function Kv({ k, slot, children }: { k: string; slot: string; children: ReactNode }) {
  return <span className="flex items-baseline justify-between gap-2"><span data-part={`${slot}-key`} className="shrink-0 text-small text-fg-faint">{k}</span>
    <span data-part={`${slot}-value`} className="text-right whitespace-nowrap">{children}</span></span>;
}

/** A part's gate reading as a whole cell: green when the part passes, amber when it fails, plain while undecided;
 *  what the gate asks in the tip above what the zone's tip says. */
function GateCell({ at, k, slot, value, ok, text, rule, tip }: {
  at: At; k: string; slot: string; value: number | null; ok: boolean | null; text: string; rule: string; tip: ReactNode;
}) {
  const said = ok === null ? null : `${ok ? "Passes" : "Fails"}: ${rule}`;
  return (
    <td className={td(at, "", ok === null ? undefined : ok ? GATE.meets : GATE.misses)}>
      <Tip content={<div className="space-y-0.5">{said && <p className={ok ? "text-meets-fg" : "text-misses-fg"}>{said}</p>}{tip}</div>}>
        <span className="block"><Kv k={k} slot={slot}>{value == null ? <span className="text-fg-ghost">{MISSING}</span>
          : <span className={ok === false ? "text-misses-fg" : "text-fg"}>{text}</span>}</Kv></span></Tip>
      {said && <span className="sr-only">{said}</span>}
    </td>
  );
}

/** A reading as a whole cell, plain: it judges nothing. */
function ReadingCell({ at, k, slot, value, tip }: { at: At; k: string; slot: string; value: number | null; tip: ReactNode }) {
  return (
    <td className={td(at, at === 7 ? CLOSES : "")}>
      <Tip content={tip}><span className="block"><Kv k={k} slot={slot}>{value == null ? <span className="text-fg-ghost">{MISSING}</span> : pctTo(value, 1)}</Kv></span></Tip>
    </td>
  );
}

/** A part not judged, from the zone's left edge: an invalid run as one chip with its causes, on a second line when long, or why in muted words. */
function NotJudged({ row, part }: { row: HistoryRow; part: Part }) {
  const u = unjudged(row, part);
  if (u.word === "invalid") return <Badge fail wrap>Invalid · {causeWord(u.causes)}</Badge>;
  if (u.word === "not replayed yet") return <span className={`${ONE} text-fg-ghost`}>Not replayed</span>;
  if (u.word.startsWith("not run · ")) return <span className={`${ONE} text-fg-faint`}>Not run · holdout failed</span>;
  return <span className={`${ONE} text-fg-faint`}>{u.word === "not run yet" ? "Not run yet" : `Not judged · ${u.word}`}</span>;
}

// A cell from column `at`, in its zone's tint unless a gate gives its own. One that does not open its zone keeps a 2px seam
// on its left, so every cell of a column starts at the same x.
export const td = (at: At, extra = "", tint: string = at < 5 ? ZONE.veto : ZONE.holdout) => `${PIN[at]} px-2 ${tint} ${at === 2 || at === 5 ? OPENS : "border-l-2 border-transparent"} ${extra}`;

/** The veto years' zone: their worst whole year against the rule (every whole year at least 0), or why they are not
 *  judged, their worst drawdown, then the whole, profitable and losing years and the worst day. */
export function VetoCells({ row }: { row: HistoryRow }) {
  const s = row.summary;
  if (!s) return <><td colSpan={2} className={td(2, "text-fg-ghost")}>{MISSING}</td><td className={td(4)} /></>;
  const v = s.veto, tip = vetoNotRun(row) ? NOT_RUN : vetoTip(s), years = needWords(s.missing.filter((m) => m.startsWith("veto ")));
  const read = v.worst_annual_return != null || v.worst_mark_max_drawdown != null;
  const readings = `Readings only: the median whole year ${pctTo(v.median_annual_return, 1)}, the worst whole year's drawdown ${pctTo(v.worst_mark_max_drawdown, 1)}, the worst day ${pctTo(v.worst_day_return, 1)}`;
  return <>
    {read ? <>
      <GateCell at={2} k="Worst yr" slot="return" value={v.worst_annual_return} ok={v.passes} text={pctTo(v.worst_annual_return, 1)} rule="every whole veto year's annual return at least 0" tip={tip} />
      <ReadingCell at={3} k="Worst DD" slot="DD" value={v.worst_mark_max_drawdown} tip={readings} /></>
      : <td colSpan={2} className={td(2)}><Tip content={years.length ? `${tip} (${years.join(", ")})` : tip}><span className="block"><NotJudged row={row} part="veto" /></span></Tip></td>}
    <td className={td(4, "tabular-nums")}>
      <Tip content={`Whole veto years ${v.whole_years} · profitable ${v.profitable_years} · losing ${v.losing_years}; the worst day ${pctTo(v.worst_day_return, 1)}, a reading only`}>
        <span className="flex items-baseline"><span data-part="years-key" className="shrink-0 text-small text-fg-faint">Years</span>
          <span data-part="years-counts" className="w-10 shrink-0 text-right">{v.whole_years}<span className="text-fg-ghost">/</span>{v.profitable_years}<span className="text-fg-ghost">/</span>{v.losing_years}</span>
          <span data-part="worst-key" className="ml-auto shrink-0 pl-2 text-small text-fg-faint">day</span>
          <span data-part="worst-value" className="w-12 shrink-0 text-right text-fg-muted">{pctTo(v.worst_day_return, 1)}</span></span></Tip></td>
  </>;
}

/** The holdout's zone: its deflated Sharpe with the earlier searches of the holdout added as trials against the gate
 *  (at least 0.5), then its return and drawdown, readings only; not judged, one note across the zone. */
export function HoldoutCells({ row, line }: { row: HistoryRow; line: HistoryLine }) {
  const s = row.summary;
  if (!s) return <td colSpan={3} className={td(5, `text-fg-ghost ${CLOSES}`)}>{MISSING}</td>;
  const h = s.holdout, d = line.discount;
  const lead = `The holdout's deflated Sharpe with ${d?.trials_with_prior ?? "the participants and the earlier searches"} trials${d?.trials_with_prior != null ? ` (${d.trials} participants and the earlier searches)` : ""}: the probability its Sharpe beats the best of that many by luck; ${h.deflated_sharpe == null ? "none" : h.deflated_sharpe.toFixed(2)} with the participants alone`;
  const readings = `Readings only: return ${pctTo(h.annual_return, 1)} a year, drawdown ${pctTo(h.mark_max_drawdown, 1)}, worst day ${pctTo(h.worst_day_return, 1)}`;
  if (h.annual_return == null) return <td colSpan={3} className={td(5, CLOSES)}><Tip content={<PriorTip line={line} lead={readings} />}><span className="block"><NotJudged row={row} part="holdout" /></span></Tip></td>;
  const dsr = h.deflated_sharpe_with_prior_trials;
  return <>
    <GateCell at={5} k="DSR" slot="dsr" value={dsr} ok={h.passes} text={dsr == null ? MISSING : dsr.toFixed(2)} rule={`the deflated Sharpe with prior trials at least ${HOLDOUT_GATE.toFixed(2)}`}
              tip={<PriorTip line={line} lead={dsr == null ? `${lead}. The holdout is undecided: ${unjudged(row, "holdout").word}` : lead} />} />
    <ReadingCell at={6} k="Return" slot="return" value={h.annual_return} tip={readings} />
    <ReadingCell at={7} k="DD" slot="DD" value={h.mark_max_drawdown} tip={readings} />
  </>;
}
