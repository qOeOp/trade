// The backtest the Runs page shows (state/shown.ts's trial) as its report gives it (model/backtest.ts), read
// at the view's commit once for the session while the trial's row in the view stays as it is. A sealed
// run's report changes only with that row (a later record masking it), not with each commit the research
// adds, so it stays on the page and the server stays unasked while the ledger moves; when the row does
// change the last answer stays until the new one is in. One that was no report is asked again at the view's
// next commit and each time it is shown again, so a service that did not answer, or the IDE out of memory reading,
// is no lasting answer. Where it is not to be had, what the page says instead.
import { getJson } from "../lib/transport";
import type { TrialReport } from "../lib/trialApi";
import { backtest, type Backtest } from "../model/backtest";
import { useView } from "../model/view";
import { reads, type Read } from "./reads";
import { useShown } from "./shown";

export type Loaded = Read<Backtest>;
const { useRead } = reads<Backtest>(async (url) => {
  const found = await getJson<TrialReport>(url);
  return found.kind === "ready" ? { kind: "ready", body: backtest(found.body) } : found;
});

/** The shown version's backtest, null when it has no research run to show. */
export function useBacktest(): Loaded | null {
  const { trial } = useShown(), at = useView().scope?.ledger_commit ?? null;
  const { read } = useRead(trial && String(trial.trial_id), trial && at && `/api/trial?trial_id=${trial.trial_id}&at=${encodeURIComponent(at)}`, JSON.stringify(trial));
  if (!trial) return null;
  return at ? read : { kind: "absent", message: "the view names no ledger commit" };
}

/** What the chart says of a backtest it does not draw: being read, refused, why it is not to be had, or no equity. */
export function backtestNote(l: Loaded | null, trial: number): string | null {
  if (!l) return null;
  if (l.kind === "reading") return `Reading trial ${trial}…`;
  if (l.kind === "absent") return `Backtest · ${l.message}`;
  if (l.kind === "refused") return `Backtest · ${l.code}: ${l.message}`;
  return l.body.starting === null ? `Backtest · trial ${trial} · starting balance not recorded` : null;
}
