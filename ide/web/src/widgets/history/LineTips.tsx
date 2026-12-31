import type { ReactNode } from "react";
import { MISSING, plural } from "../../lib/format";
import type { HistoryLine } from "../../lib/historyApi";
import { carriedWords, priorGroups, priorTrials } from "../../model/history";

/** A small badge: a tinted fill, no border; `fail` in the fail colour, else muted. */
export const Badge = ({ children, fail = false, wrap = false }: { children: ReactNode; fail?: boolean; wrap?: boolean }) => (
  <span className={`rounded-control px-1 text-small ${wrap ? "inline-block leading-tight wrap-anywhere" : "inline-flex h-[18px] shrink-0 items-center whitespace-nowrap"} ${fail ? "bg-fail/18 text-fail-fg" : "bg-grid text-fg-muted"}`}>{children}</span>
);

/** The instruments named, at most six, sorted, then how many more: "BTCUSDT, ETHUSDT +412 more". */
const instrumentWords = (names: readonly string[]) => {
  const sorted = [...names].sort(), shown = sorted.slice(0, 6).join(", ");
  return sorted.length > 6 ? `${shown} +${sorted.length - 6} more` : shown;
};

/** The holdout's earlier searches in this ledger and those of earlier version lines, which the holdout verdict and the deflated Sharpe are to be read
 *  with, counted by line and purpose and by version line. The deflated Sharpe counts this line's participants, and those that lost their
 *  evidence after their holdout ran. */
export function PriorTip({ line, lead }: { line: HistoryLine; lead?: string }) {
  const n = priorTrials(line), groups = priorGroups(line), carried = carriedWords(line), p = line.holdout_prior_trials;
  return (
    <div className="space-y-0.5">
      {lead && <p>{lead}</p>}
      <p className="font-semibold">Earlier searches of this holdout</p>
      {n == null ? <p>Not read: the history test gave no count for this line</p>
        : <p>{n === 0 ? "No counted trial overlapped the holdout" : `${plural(n, "counted trial")} on the line's instruments overlapped the holdout`}
            {p && p.instruments.length > 0 && ` (${instrumentWords(p.instruments)})`}; its own history trials are left out</p>}
      {groups.map((g) => <p key={g}>{g}</p>)}
      {carried.map((words) => <p key={words}>{words}</p>)}
      <p>Searches before v0.4, or outside these ledgers, are not counted, so none here does not mean the holdout is unseen. The holdout's gate reads its DSR with these searches added to this line's trials.</p>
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
