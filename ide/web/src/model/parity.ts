// Gate B: a running paper run compared with its replay after the UTC day boundary of run days 1, 2, 4, 8, … (paper/parity.py due,
// docs/plans/paper-parity-gates-20261207.zh.md). A divergence is a decision the replay makes otherwise for no known
// cause: the run no longer shows how the candidate trades. The release sends it as a Telegram notice too.
import type { PaperRun } from "../lib/paperApi";

/** Whether the run's latest in-run comparison diverged from its replay. */
export const diverged = (run: PaperRun): boolean => run.parity?.state === "diverged";
/** That mark in a few words, in the fail tone wherever it shows (run row, run page). */
export const DIVERGED = "Diverges from replay";
/** What the mark means, with the comparison's own reason and boundary. */
export const divergedText = (run: PaperRun): string =>
  `Compared with its replay up to ${run.parity?.boundary ?? "a day boundary"}: ${run.parity?.reason ?? "a difference with no known cause"}`;
/** Whether nothing has compared the run with its replay for a while: two failed tries in a row (hourly retries
 *  included), still so while the next try runs, or a boundary passed while waiting for memory (the release host's
 *  notice, deploy/notices.py parity-failed). A workstation sends no notice, so the page is where it shows. */
export const uncompared = (run: PaperRun): boolean => {
  const state = run.parity?.state, failures = run.parity?.failures ?? 0;
  return (state === "failed" || state === "comparing") && failures >= 2 || state === "waiting" && failures >= 1;
};
/** That mark in a few words. */
export const UNCOMPARED = "Not compared with replay";
/** What the mark means, with the last try's boundary and reason. */
export const uncomparedText = (run: PaperRun): string =>
  `${run.parity?.failures ?? 0} tries in a row could not compare it with its replay (last at ${run.parity?.boundary ?? "a day boundary"}): ${run.parity?.reason ?? "no reason given"}`;
