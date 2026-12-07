// Gate B: a running paper run compared with its replay after each UTC day boundary (paper/serve.py check_parity,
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
