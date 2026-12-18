import type { ReactNode } from "react";
import { MISSING, plural } from "../../lib/format";
import type { HistoryLine } from "../../lib/historyApi";
import { priorGroups, priorTrials } from "../../model/history";
import { HistoryTile } from "../../ui/HistoryTile";
import { ReplayBar, TargetMeter } from "../ProgressMarks";

/** A small badge: a tinted fill, no border; `fail` in the fail colour, else muted. */
export const Badge = ({ children, fail = false }: { children: ReactNode; fail?: boolean }) => (
  <span className={`inline-flex h-[18px] shrink-0 items-center rounded-control px-1 text-small whitespace-nowrap ${fail ? "bg-fail/18 text-fail-fg" : "bg-grid text-fg-muted"}`}>{children}</span>
);

/** The instruments named, at most six, sorted, then how many more: "BTCUSDT, ETHUSDT +412 more". */
const instrumentWords = (names: readonly string[]) => {
  const sorted = [...names].sort(), shown = sorted.slice(0, 6).join(", ");
  return sorted.length > 6 ? `${shown} +${sorted.length - 6} more` : shown;
};

/** The holdout's earlier searches in this ledger, which the holdout verdict and the deflated Sharpe are to be read
 *  with, counted by line and purpose and by instrument. The deflated Sharpe counts only this line's participants. */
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
      <p>Searches outside this ledger are not counted, so none here does not mean the holdout is unseen. The DSR's tip adds these searches to the participants as trials.</p>
    </div>
  );
}

/** The participants a line's test leaves out for want of economic evidence now, with the reasons. */
export function LeftOut({ left }: { left: NonNullable<HistoryLine["without_economic_evidence"]> }) {
  return (
    <div className="space-y-0.5">
      <p className="font-semibold">Left out: no economic evidence</p>
      <p>A participant whose latest research run has none now (a failed source review, no real activity) is not replayed or judged here: no row, no reading.</p>
      {left.map((l) => <p key={l.run}>{l.candidate ?? l.source_sha256.slice(0, 12)}: {l.reasons.join("; ") || MISSING}</p>)}
    </div>
  );
}

/** A legend entry: its sample in a fixed box, so the words of every entry start on one edge, then what it means. */
const Key = ({ sample, children }: { sample: ReactNode; children: ReactNode }) =>
  <div className="flex min-w-0 items-center gap-3"><span className="flex w-28 shrink-0 justify-end">{sample}</span><span className="min-w-0">{children}</span></div>;

/** What the marks mean, once for the page, as a grid. */
export function Legend({ shortDays }: { shortDays: number }) {
  return (
    <div className="sticky left-0 mt-4 grid w-[calc(100cqw-16px)] grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-x-6 gap-y-2 px-2 text-small text-fg-faint">
      <Key sample={<TargetMeter value={0.24} target={0.2} kind="return" />}>holds: return past the target, DD under it; the target at mid-track</Key>
      <Key sample={<TargetMeter value={0.12} target={0.2} kind="return" />}>short of the target</Key>
      <Key sample={<ReplayBar valid={6} invalid={2} total={12} />}>replayed · invalid · not run yet</Key>
      <Key sample={<span>★</span>}>a read segment meeting both</Key>
      <Key sample={<HistoryTile small step={2} quiet={false} short={false} meets={false} partial>part</HistoryTile>}>part of a year</Key>
      <Key sample={<HistoryTile small step={null} quiet={false} short meets={false} partial={false}>short</HistoryTile>}>under {shortDays} days, not counted</Key>
      <Key sample={<HistoryTile small step={null} quiet invalid short={false} meets={false} partial={false}>Invalid</HistoryTile>}>invalid run, its cause under</Key>
    </div>
  );
}
