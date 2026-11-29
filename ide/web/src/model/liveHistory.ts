// The launch page's closing history test row (live/admission.py): preparing a run is refused LIVE_CANDIDATE_FALSIFIED or
// LIVE_HISTORY_UNDECIDED unless the candidate's line judged it on the holdout and it met the targets. The page asks the
// serving Live control for the same decision and says it first, since no other row can make up for it.
import type { LaunchRow } from "./liveLaunch";
import type { LiveHistoryRead } from "./liveTrading";

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

/** The history row: the closing history test that preparation refuses on (LIVE_CANDIDATE_FALSIFIED, _UNDECIDED), said
 *  before anything else is asked of the user, since no other row can make up for it. */
export function historyRow(history: LiveHistoryRead | null, waiting: boolean, missing: string | null): LaunchRow {
  const base = { id: "history", label: "Closing history test", source: "Research ledger, read by the Live service", editable: false, required: true };
  if (!history) return { ...base, value: null, mark: waiting ? "wait" : "fail", reason: missing };
  const { state, line, judgedOn, holdout } = history, only = "Live runs only a candidate the test passed; select another version.";
  const read = (n: number | null | undefined) => n == null ? "unread" : percent(n);
  return { ...base, value: { passed: "Passed", falsified: "Falsified", undecided: "Undecided", checking: null, unknown: null }[state],
    mark: state === "passed" ? "pass" : state === "falsified" || state === "undecided" ? "fail" : "wait",
    reason: state === "passed" ? `Line ${line} judged it on the ${judgedOn}: it meets the targets.`
      : state === "falsified" ? `Line ${line} judged it on the ${judgedOn} and it misses the targets: holdout ${read(holdout?.annualReturn)} a year, drawdown ${read(holdout?.maxDrawdown)}. ${only}`
      : state === "undecided" ? history.missing.join() === "line history"
        ? "No closing history test of it yet. The Agent runs line history on its open line; Live then reads the verdict."
        : `Not decided: ${history.missing.join("; ")}. ${only}`
      : state === "checking" ? "Reading the verdict from the research ledger." : "The Live service did not answer just now. It is asked again in a moment." };
}

/** A target row: the candidate's development-period reading against the line's target, shown only, since the closing
 *  history test above is what decides (`selected`: a version is selected). */
export const targetRow = (selected: boolean, label: string, got: number | null, want: number | null | undefined, higher: boolean): LaunchRow => ({
  id: label, label, value: got === null ? null : percent(got), source: "Research reading of this candidate", editable: false, required: false,
  mark: got === null || want == null ? "shown" : (higher ? got >= want : got <= want) ? "pass" : "fail",
  reason: !selected ? "Shown once a version is selected." : want == null ? "Your line has no target set. Shown only; it does not block starting."
    : got === null ? `Target ${higher ? "at least" : "at most"} ${percent(want)}. No research reading of this candidate in the graph drawn.`
    : `Target ${higher ? "at least" : "at most"} ${percent(want)}, read over the development period. Shown only: the closing history test decides.`,
});

/** Why Check account stays closed on the history test, or null once it passed. */
export const historyBlocker = (history: LiveHistoryRead | null | undefined) =>
  history?.state === "passed" ? null : history?.state === "falsified" || history?.state === "undecided"
    ? "Needs a candidate its closing history test passed (Strategy: Closing history test)." : "Waiting for the closing history test (Strategy: Closing history test).";
