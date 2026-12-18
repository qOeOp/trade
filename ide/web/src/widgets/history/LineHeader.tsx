import type { ReactNode } from "react";
import { MISSING, plural } from "../../lib/format";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { priorGroups, priorTrials } from "../../model/history";
import { invalidAt, needWords, partReading, pctTarget, pctTo, points, widths, type Column } from "../../model/historyLine";
import { tileWord, verdictCounts, type Part } from "../../model/historyReading";
import { NearMark } from "../../ui/HistoryTile";
import { Tip } from "../../ui/Tip";
import { ProgressBar } from "./Meter";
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

/** A card: one group of the header, on the island-alt surface with a hairline edge. */
const CARD = "min-w-0 rounded-card border border-card-border bg-island-alt px-3 py-2";

/** A stat: a small muted label over its value, and under it a small note; `size` the value's type step. */
function Stat({ label, value, note, tone = "text-fg", size = "value", tip }: {
  label: ReactNode; value: ReactNode; note?: ReactNode; tone?: string; size?: "value" | "ui"; tip?: ReactNode;
}) {
  const body = (
    <div className="min-w-0">
      <div className="truncate text-small text-fg-faint">{label}</div>
      <div className={`truncate font-semibold tabular-nums ${size === "value" ? "text-value" : "text-ui"} ${tone}`}>{value}</div>
      {note != null && <div className="truncate text-small text-fg-faint">{note}</div>}
    </div>
  );
  return tip ? <Tip content={tip}>{body}</Tip> : body;
}

/** A part of the closest participant as stats: each target it falls short of, its reading and the gap; that it holds;
 *  or why it is not judged. */
function PartStats({ row, line, part }: { row: HistoryRow; line: HistoryLine; part: Part }) {
  const r = partReading(row, line.targets, part), name = part === "veto" ? "Veto years" : "Holdout";
  if (r.short.length) return (
    <div className="grid min-w-0 grid-cols-2 gap-3">{r.short.slice(0, 2).map((f) => (
      <Stat key={f.measure} label={`${name} ${f.measure}`} value={pctTo(f.value, 1)} tone="text-misses-fg"
            note={<>gap <span className="text-misses-fg">{points(f.gap)} pts</span></>}
            tip={`${part} ${f.measure} ${pctTo(f.value, 2)} ${f.measure === "return" ? "<" : ">"} ${pctTarget(f.target)}`} />))}</div>);
  if (r.holds) {
    const unread = r.unread.map((x) => `${x.measure} not read${x.why ? ` (${x.why})` : ""}`).join(" · ");
    const held = !r.unread.length ? "Holds both" : r.unread.length > 1 ? "Holds" : `${r.unread[0]!.measure === "return" ? "DD" : "Return"} holds`;
    return <Stat label={name} value={held} tone="text-meets-fg" note={unread || "within both targets"} />;
  }
  const why = r.why === "no whole veto year" ? "no whole year" : r.why ?? "misses";
  return <Stat label={name} value="Not judged" tone="text-fg-muted" note={why} />;
}

/** The verdict of the line as a badge in its tone. */
function VerdictBadge({ line }: { line: HistoryLine }) {
  const c = verdictCounts(line);
  const [text, tone] = !line.targets ? ["No targets set", "border-line-strong text-fg-faint"] : c.meets ? [`${c.meets} of ${line.rows.length} meet the targets`, "border-meets text-meets-fg"]
    : c.undecided ? ["None meets yet", "border-misses text-misses-fg"] : ["No participant meets the targets", "border-misses text-misses-fg"];
  return <span className={`inline-flex shrink-0 items-center rounded-badge border px-2 text-ui font-semibold ${tone}`}>{text}</span>;
}

/** A line's header: three cards over the table's own column bands, so each sits over the columns it speaks for. Who
 *  took part, pinned with the participant and verdict columns; the verdict and the closest participant's readings, each
 *  part over its own meters; the replays, each segment's invalid runs as a badge over that segment's slot. */
export function LineHeader({ line, cols, near, prefix }: { line: HistoryLine; cols: readonly Column[]; near: HistoryRow | null; prefix: string }) {
  const narrow = useNarrow(), fill = usePaneWidth(), c = verdictCounts(line), p = line.progress, left = line.without_economic_evidence ?? [], n = priorTrials(line);
  const waits = near?.summary && near.summary.meets_targets === null ? needWords(near.summary.missing) : [];
  const name = near ? (near.candidate ?? near.source_sha256.slice(0, 12)) : null, short = name && prefix && name.startsWith(prefix) ? name.slice(prefix.length) : name;
  const invalid = cols.map((col) => (col.kind === "holdout_year" || col.none ? null : invalidAt(line, col)));
  const placed = invalid.reduce((a, x) => a + (x?.count ?? 0), 0);
  return (
    <div className="grid w-max pb-3" style={{ gridTemplateColumns: widths(cols, narrow, fill).map((w) => `${w}px`).join(" ") }}>
      <div className={`${CARD} sticky left-0 z-10 mr-3 flex flex-col gap-2`} style={{ gridColumn: "1 / span 2" }}>
        <div className="min-w-0">
          <Tip content={line.image ? `Every segment is replayed on a corrected runtime image (${line.image.split("@").pop()?.slice(0, 19)}); the runs before the move are not read` : null}>
            <h2 className="truncate text-h1 font-bold">{line.line}</h2></Tip>
          <div className="flex min-w-0 items-center gap-2 text-small text-fg-faint">
            <span className="shrink-0 rounded-badge bg-pressed px-1.5 text-badge text-fg">{line.closed ? "Closed" : "Closing"}</span>
            <Tip content={left.length ? <LeftOut left={left} /> : null}><span className="truncate">{line.without_economic_evidence === undefined ? "left out unknown" : `${left.length || "none"} left out`}</span></Tip></div></div>
        <div className="grid grid-cols-[repeat(3,max-content)] gap-x-6 gap-y-2">
          <Stat label="Meet" value={c.meets} tone="text-meets-fg" /><Stat label="Miss" value={c.misses} tone="text-misses-fg" /><Stat label="Undecided" value={c.undecided} tone="text-fg-muted" />
          <Stat size="ui" label="Participants" value={line.participants} />
          <Stat size="ui" label="Trials" value={line.research_trials} />
          <Stat size="ui" label="Searches" value={n ?? MISSING} note="of holdout" tip={<PriorTip line={line} />} /></div>
      </div>
      <div className={`${CARD} mr-3 grid grid-cols-subgrid content-start gap-y-2`} style={{ gridColumn: "3 / span 4" }}>
        <div className="col-span-4 flex min-w-0 items-center gap-3"><VerdictBadge line={line} />
          {c.undecided > 0 && line.targets && <span className="truncate text-fg-muted">{c.undecided} undecided</span>}</div>
        {near ? <>
          <div className="col-span-4 flex min-w-0 items-center gap-1.5 whitespace-nowrap"><NearMark className="h-3 shrink-0" /><span className="text-fg-faint">Closest</span>
            <Tip content={name}><span className="font-semibold">{short}</span></Tip>
            {waits.length > 0 && <span className="truncate text-fg-faint">· waits on {waits.join(", ")}</span>}</div>
          <div className="col-span-2 min-w-0 pr-3"><PartStats row={near} line={line} part="veto" /></div>
          <div className="col-span-2 min-w-0"><PartStats row={near} line={line} part="holdout" /></div>
        </> : <div className="col-span-4 text-fg-faint">{line.targets ? "No participant has a reading yet" : "Set the line's targets to judge its participants"}</div>}
      </div>
      <div className={`${CARD} grid grid-cols-subgrid content-start gap-y-2`} style={{ gridColumn: `7 / span ${cols.length}` }}>
        <div className="flex min-w-0 items-end gap-3" style={{ gridColumn: `1 / span ${cols.length}` }}>
          <Stat label="Segments replayed" value={p ? <>{p.with_run}<span className="text-fg-faint"> / {p.segments}</span></> : MISSING} />
          {p && <span className="mb-2"><ProgressBar line={line} width={160} /></span>}
          {p && (p.invalid === 0 ? <span className="mb-1.5 text-small text-fg-faint">none invalid</span>
            : placed !== p.invalid && <span className="mb-1.5 truncate text-small text-fail-fg">{p.invalid - placed} invalid elsewhere</span>)}</div>
        {cols.map((col, i) => {
          const x = invalid[i];
          return <div key={col.id} className="flex min-w-0 flex-col items-center gap-0.5 text-small" style={{ gridColumn: i + 1, gridRow: 2 }}>
            {x && x.count > 0 && <><span className="rounded-badge border border-fail px-1.5 font-semibold whitespace-nowrap text-fail-fg">{x.count} invalid</span>
              {x.causes.slice(0, 2).map(([w, k]) => <span key={w} className="max-w-full truncate text-fail-fg">{tileWord(w)}{x.causes.length > 1 && <span className="text-fg-faint"> {k}</span>}</span>)}</>}
          </div>;
        })}
      </div>
    </div>
  );
}
