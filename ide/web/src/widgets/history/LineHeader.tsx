import type { ReactNode } from "react";
import { MISSING, pct, plural } from "../../lib/format";
import type { HistoryLine } from "../../lib/historyApi";
import { priorGroups, priorTrials } from "../../model/history";
import { verdictCounts } from "../../model/historyReading";
import { Tip } from "../../ui/Tip";
import { LineMap } from "../ScatterLineMap";

/** What a line's `holdout_prior_trials` says in words: the holdout's earlier searches in this ledger, which the holdout
 *  verdict and the deflated Sharpe are to be read with. The deflated Sharpe counts only this line's participants. */
const priorWords = (line: HistoryLine) => {
  const n = priorTrials(line);
  return n == null ? "unknown" : n === 0 ? "none in this ledger" : plural(n, "earlier trial");
};
export function PriorTip({ line, lead }: { line: HistoryLine; lead?: string }) {
  const n = priorTrials(line), groups = priorGroups(line), p = line.holdout_prior_trials;
  return (
    <div className="space-y-0.5">
      {lead && <p>{lead}</p>}
      <p className="font-semibold">Earlier searches of this holdout</p>
      {n == null ? <p>Not read: the history test gave no count for this line</p>
        : <p>{n === 0 ? "No counted trial in this ledger overlapped the holdout" : `${plural(n, "counted trial")} on the line's instruments overlapped the holdout`}
            {p && p.instruments.length > 0 && ` (${plural(p.instruments.length, "instrument")})`}; its own history trials are left out</p>}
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

/** One secondary fact of a line's header, inline: its label muted before its value. */
function Fact({ label, tip, children }: { label: string; tip?: ReactNode; children: ReactNode }) {
  const body = <span className="whitespace-nowrap"><span className="text-fg-faint">{label} </span>{children}</span>;
  return tip ? <Tip content={tip}>{body}</Tip> : body;
}

/** A line's header, set apart from the line above by space and a rule: the line's name as the heading with whether it
 *  is closed, then what a reader looks for first (the verdict counts and how far the replays are), then the other facts
 *  on one muted line. The cell spans the whole table, so the strip is held to the visible width and sticks to the left:
 *  it wraps in view and stays there when the table scrolls sideways. The visible width is the scroll pane's (`100cqw`),
 *  not the window's, so a tool window beside it does not cut it. */
export function LineHeader({ line, colSpan, hidden, first, closest, detail }: { line: HistoryLine; colSpan: number; hidden: { edge: number; cause: number }; first: boolean;
  closest: { run: number; name: string; why: readonly string[]; meets: boolean | null } | null; detail: boolean }) {
  const t = line.targets, left = line.without_economic_evidence ?? [], counts = verdictCounts(line), p = line.progress;
  return (
    <tr className="bg-island-alt">
      <th colSpan={colSpan} className={`sticky left-0 px-0 pb-2 text-left font-normal ${first ? "pt-2" : "border-t-4 border-island pt-6"}`}>
        <div className="sticky left-0 flex max-w-[100cqw] flex-wrap items-start gap-x-6 gap-y-2 px-2"><div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
            <Tip content={line.image ? `Every segment is replayed on a corrected runtime image (${line.image.split("@").pop()?.slice(0, 19)}); the runs before the move are not read` : null}>
              <span className="flex items-baseline gap-2"><span className="font-mono text-value font-semibold text-fg">{line.line}</span>
                <span className={`rounded-xs px-1.5 text-badge ${line.closed ? "bg-row-hover text-fg-muted" : "bg-pressed text-fg"}`}>{line.closed ? "Closed" : "Closing"}</span></span></Tip>
            <Tip content="Each participant's combined verdict on the veto years and the holdout">
              <span className="text-ui"><span className="text-meets-fg">{counts.meets} meet</span> · <span className="text-misses-fg">{counts.misses} miss</span> · <span className="text-fg-muted">{counts.undecided} undecided</span></span></Tip>
            {p && <Tip content="Planned segments with something to trade that have a run; a segment under way or interrupted has none yet">
              <span className="text-ui text-fg-muted">{p.with_run} of {p.segments} segments replayed{p.invalid ? ` · ${plural(p.invalid, "invalid")}` : ""}</span></Tip>}
            {hidden.edge + hidden.cause > 0 && <span className="text-ui text-fg-faint">
              {[hidden.edge && `${hidden.edge} with no edge hidden`, hidden.cause && `${hidden.cause} hidden by cause`].filter(Boolean).join(" · ")}</span>}
          </div>
          {closest && <p className="text-ui">
            <span className="text-fg-faint">Closest </span><span className="font-mono">{closest.name}</span>
            {closest.why.length ? <span className="text-misses-fg"> · {closest.why.join(" · ")}</span>
              : closest.meets ? <span className="text-meets-fg"> · meets both targets</span>
              : <span className="text-fg-muted"> · nothing short yet, undecided until every part is read</span>}</p>}
          {detail && <div className="flex flex-wrap gap-x-6 gap-y-1 text-small">
            <Fact label="Targets">{t ? `drawdown ≤ ${pct(t.max_drawdown)} · return ≥ ${pct(t.annual_return)}` : MISSING}</Fact>
            <Fact label="Development">{line.dev_start} to {line.dev_end}</Fact>
            <Fact label="Participants">{line.participants}</Fact>
            <Fact label="Research trials">{line.research_trials}</Fact>
            <Fact label="Holdout searches" tip={<PriorTip line={line} />}><span className={priorTrials(line) ? "text-fg" : "text-fg-muted"}>{priorWords(line)}</span></Fact>
            <Fact label="Sources left out" tip={left.length ? <LeftOut left={left} /> : undefined}>
              {line.without_economic_evidence === undefined ? MISSING : left.length ? plural(left.length, "source") : <span className="text-fg-muted">none</span>}</Fact>
          </div>}
        </div><LineMap line={line} closest={closest?.run ?? null} /></div>
      </th>
    </tr>
  );
}
