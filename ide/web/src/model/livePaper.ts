// The launch page's Paper reconciliation row (live/reconcile.py): preparing a run is refused LIVE_PAPER_UNRECONCILED
// until the serving Live control, comparing in the background, holds a sealed Paper run of the candidate's source on
// these contracts that matches its replay. The page asks the same control and says where that comparison stands.
import type { LaunchRow } from "./liveLaunch";
import type { LivePaperRead } from "./liveTrading";

const LABEL = "Paper reconciliation", SOURCE = "Paper runs, compared by the Live service";
/** The control's reasons as sentences: "no sealed … code" → "No sealed … code." */
const said = (reasons: readonly string[]) => reasons.map((r) => `${r.charAt(0).toUpperCase()}${r.slice(1)}${/[.?!]$/.test(r) ? "" : "."}`).join(" ");

/** This version's Paper run that is not sealed yet (one per version at a time), and whether it trades these contracts. */
export type PaperActive = { paperId: number; same: boolean } | null;

/** What the row offers: open the version's unsealed Paper run, start one on these contracts, or nothing (it
 *  reconciles, or Live has not answered). */
export const paperAction = (paper: LivePaperRead | null, active: PaperActive): "open" | "start" | null =>
  !paper || paper.state === "reconciled" || paper.state === "unknown" ? null : active ? "open" : "start";

/** What remains while the version's Paper run is unsealed: sealing it, and the market covering it. */
const remains = (active: NonNullable<PaperActive>) => active.same
  ? `Paper run ${active.paperId} runs this version on these contracts. Stop it on its run page to seal it; Live compares it once the market covers its minutes.`
  : `Paper run ${active.paperId} runs this version on other contracts; a version runs once at a time. Stop it on its run page, then run these.`;

/** The row for `paper` (null until a found candidate has valid contracts: then `waiting` and `missing` say why). */
export function paperRow(paper: LivePaperRead | null, waiting: boolean, missing: string, active: PaperActive = null): LaunchRow {
  if (!paper) return { id: "paper", label: LABEL, value: null, source: SOURCE, editable: false, required: true, mark: waiting ? "wait" : "fail", reason: missing };
  const { state, paperId, reasons } = paper;
  return { id: "paper", label: LABEL, source: SOURCE, editable: false, required: true,
    value: state === "reconciled" ? `Paper ${paperId}` : state === "unreconciled" ? "None" : state === "failed" ? "Failed" : null,
    mark: state === "reconciled" ? "pass" : state === "unreconciled" || state === "failed" ? "fail" : "wait",
    reason: state === "reconciled" ? "This sealed Paper run of the source on these contracts matches its replay."
      : state === "unreconciled" ? `${said(reasons)} ${active ? remains(active) : "Run it in Paper on these contracts; once that run is sealed and the market covers it, Live compares it again."}`
      : state === "failed" ? `${said(reasons)} Live compares again on its own; Check account opens once a run matches.`
      : state === "checking" ? `Checking: Live is comparing this source's Paper runs with their replay. Check account opens once one matches.${reasons.length ? ` ${said(reasons)}` : ""}${active ? ` ${remains(active)}` : ""}`
      : "The Live service did not answer just now. It is asked again in a moment." };
}

/** What the account check waits for on the Paper side, or null once a run reconciles. */
export const paperBlocker = (paper: LivePaperRead | null): string | null =>
  paper?.state === "reconciled" ? null : paper?.state === "unreconciled" ? "Needs a reconciled Paper run first (Strategy: Paper reconciliation)."
  : paper?.state === "failed" ? "The Paper comparison failed (Strategy: Paper reconciliation)." : "Waiting for the Paper reconciliation (Strategy).";
