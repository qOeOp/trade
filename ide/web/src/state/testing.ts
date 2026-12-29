// The drawn line's multiple-testing reading and its runs' deflated Sharpe ranges (`research multiple-testing`, from the
// page's own server under /api/testing), read at the view's ledger commit while a backtest's reliability shows: they move
// with every overlapping trial until the line closes, so the sealed report leaves them out. While a newer commit is read the line's last
// answer stays.
import { useMemo } from "react";
import { getJson } from "../lib/transport";
import type { Gate } from "../model/semantics";
import { useView } from "../model/view";
import { reads } from "./reads";

export type Testing = {
  multiple_testing: { effective_trials: number | null; trials_with_sweeps: number } | null;
  /** By trial ID: the probability that the run's Sharpe is above the best of that many trials, at each count, and the
   *  closing rule's development gate on the effective-trials end (null, undecided, when it cannot be computed). */
  deflated_sharpe: Record<string, { effective_trials: number | null; trials_with_sweeps: number | null; development_passes: boolean | null } | null>;
};
const { useRead, useHeld } = reads<Testing>(getJson);

/** The drawn line's reading, read while the calling component is mounted. */
export function useTesting() {
  const { line, scope } = useView(), at = scope?.ledger_commit ?? null;
  return useRead(line.name, at && `/api/testing?${new URLSearchParams({ line: line.name, at })}`, at ?? "");
}

/** The development gate (model/semantics.ts Gate) of the newest of `trials` the drawn line's reading covers, read by
 *  no call here: a version or run shows a verdict only once something on the page has read the reading (useTesting),
 *  and only while it is the view's commit's. */
export function useGates(): (trials: readonly number[]) => Gate {
  const { line, scope } = useView(), at = scope?.ledger_commit ?? null, { version, read, newer } = useHeld(line.name);
  const ranges = version === at && read.kind === "ready" && !newer ? read.body.deflated_sharpe : null;
  return useMemo(() => (trials: readonly number[]): Gate => {
    if (!ranges) return undefined;
    const trial = [...trials].reverse().find((t) => ranges[String(t)]);
    return trial === undefined ? undefined : ranges[String(trial)]!.development_passes;
  }, [ranges]);
}
