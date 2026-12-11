// The launch page's rows that the serving Live control decides, each said as preparation or the start would refuse it:
// the closing history test, the Paper reconciliation and the replay at the wallet.
import type { LaunchRow, LiveEvidenceRead, LiveHistoryRead, LivePaperRead, LiveWalletReplay } from "./liveTrading";
import { percent } from "./liveLaunchText";

// The launch page's closing history test row (live/admission.py): preparing a run is refused LIVE_CANDIDATE_FALSIFIED or
// LIVE_HISTORY_UNDECIDED unless the candidate's line decided it and did not falsify it. The page asks the
// serving Live control for the same decision and says it first, since no other row can make up for it.

/** The history row: the closing history test that preparation refuses on (LIVE_CANDIDATE_FALSIFIED, _UNDECIDED), said
 *  before anything else is asked of the user, since no other row can make up for it. */
export function historyRow(history: LiveHistoryRead | null, waiting: boolean, missing: string | null): LaunchRow {
  const base = { id: "history", label: "Closing history test", source: "Research ledger, read by the Live service", editable: false, required: true };
  if (!history) return { ...base, value: null, mark: waiting ? "wait" : "fail", reason: missing };
  const { state, line, judgedOn } = history, only = "Live runs only a candidate the test did not falsify; select another version.";
  return { ...base, value: { unfalsified: "Not falsified", falsified: "Falsified", undecided: "Undecided", checking: null, unknown: null }[state],
    mark: state === "unfalsified" ? "pass" : state === "falsified" || state === "undecided" ? "fail" : "wait",
    reason: state === "unfalsified" ? `Line ${line} judged it on the ${judgedOn} and did not falsify it. The test only rejects what clearly broke; it does not accept a candidate.`
      : state === "falsified" ? `Line ${line} falsified it on the ${judgedOn}${history.falsifiedBy.length ? ` (${history.falsifiedBy.join(", ")})` : ""}. ${only}`
      : state === "undecided" ? history.missing.join() === "line history"
        ? "No closing history test of it yet. Only its open line's test can decide it, if it passed a research run before that test began."
        : `Not decided: ${history.missing.join("; ")}. ${only}`
      : state === "checking" ? "Reading the verdict from the research ledger." : "The Live service did not answer just now. It is asked again in a moment." };
}

/** A target row: the candidate's development-period reading against the line's target, shown only, since the closing
 *  history test above is what decides (`selected`: a version is selected). */
export const targetRow = (selected: boolean, label: string, got: number | null, want: number | null | undefined, higher: boolean): LaunchRow => ({
  id: label, label, value: got === null ? null : percent(got), source: "Research reading of this candidate", editable: false, required: false,
  mark: got === null || want == null ? "shown" : (higher ? got >= want : got <= want) ? "pass" : "fail",
  reason: !selected ? "Shown once a version is selected." : want == null ? "Your line has no target set. Shown only; it does not block starting."
    : got === null ? `Target ${higher ? "at least" : "at most"} ${percent(want)}. No research reading of this candidate to show.`
    : `Target ${higher ? "at least" : "at most"} ${percent(want)}, read over the development period. Shown only: the closing history test decides.`,
});

/** Why Check account stays closed on the history test, or null once it did not falsify the candidate. */
export const historyBlocker = (history: LiveHistoryRead | null | undefined) =>
  history?.state === "unfalsified" ? null : history?.state === "falsified" || history?.state === "undecided"
    ? "Needs a candidate its closing history test did not falsify (Strategy: Closing history test)." : "Waiting for the closing history test (Strategy: Closing history test).";

// The launch page's Paper reconciliation row (live/reconcile.py): starting a run is refused LIVE_PAPER_UNRECONCILED
// until the serving Live control, comparing in the background, holds a sealed Paper run of the candidate's source on
// these contracts that matches its replay. The page asks the same control and says where that comparison stands.

const LABEL = "Paper reconciliation", SOURCE = "Paper runs, compared by the Live service";
/** The control's reasons as sentences: "no sealed … code" → "No sealed … code." */
const said = (reasons: readonly string[]) => reasons.map((r) => `${r.charAt(0).toUpperCase()}${r.slice(1)}${/[.?!]$/.test(r) ? "" : "."}`).join(" ");

/** This version's Paper run that is not sealed yet (one per version at a time), and whether it trades these contracts. */
type PaperActive = { paperId: number; same: boolean } | null;

/** What the row offers: open the version's unsealed Paper run, start one on these contracts, or nothing (it
 *  reconciles, or Live has not answered). */
export const paperAction = (paper: LivePaperRead | null, active: PaperActive): "open" | "start" | null =>
  !paper || paper.state === "reconciled" || paper.state === "unknown" ? null : active ? "open" : "start";

/** How long a Paper run must run before it can back Live (live/reconcile.py BOUNDARIES, Gate A). */
const SPAN = "Live needs a run that crossed two UTC midnights and ran ten minutes past the second";

/** What remains while the version's Paper run is unsealed: its span, sealing it, and the market covering it. */
const remains = (active: NonNullable<PaperActive>) => active.same
  ? `Paper run ${active.paperId} runs this version on these contracts. ${SPAN}: stop it on its run page only after that, to seal it; Live compares it once the market covers its minutes.`
  : `Paper run ${active.paperId} runs this version on other contracts; a version runs once at a time. Stop it on its run page, then run these.`;

/** The row for `paper` (null until a found candidate has valid contracts: then `waiting` and `missing` say why). */
export function paperRow(paper: LivePaperRead | null, waiting: boolean, missing: string, active: PaperActive = null): LaunchRow {
  if (!paper) return { id: "paper", label: LABEL, value: null, source: SOURCE, editable: false, required: true, mark: waiting ? "wait" : "fail", reason: missing };
  const { state, paperId, reasons } = paper;
  return { id: "paper", label: LABEL, source: SOURCE, editable: false, required: true,
    value: state === "reconciled" ? `Paper ${paperId}` : state === "unreconciled" ? "None" : state === "failed" ? "Failed" : null,
    mark: state === "reconciled" ? "pass" : state === "unreconciled" || state === "failed" ? "fail" : "wait",
    reason: state === "reconciled" ? "This sealed Paper run of the source on these contracts matches its replay."
      : state === "unreconciled" ? `${said(reasons)} ${active ? remains(active) : `Run it in Paper on these contracts. ${SPAN}; once that run is sealed and the market covers it, Live compares it again.`}`
      : state === "failed" ? `${said(reasons)} Live compares again on its own; Start opens once a run matches.`
      : state === "checking" ? `Checking: Live is comparing this source's Paper runs with their replay. Start opens once one matches.${reasons.length ? ` ${said(reasons)}` : ""}${active ? ` ${remains(active)}` : ""}`
      : "The Live service did not answer just now. It is asked again in a moment." };
}

// The launch page's "Replay at wallet" row (engine/live_venue.py require_evidence): a run starts only near a replay of
// its source, within the tolerance of the USDT wallet the account check reads. A sealed research run starts at the
// research balance, so the serving Live control replays one from the wallet when asked (live/wallet_replay.py): the
// row compares, offers that replay, and says how it went.

const REFUSED: Record<string, string> = {
  LIVE_REPLAY_BUSY: "Live is replaying another candidate or balance; ask again once it ends.",
  LIVE_REPLAY_BASE_MISSING: "No passed sealed run of this candidate on these contracts at this leverage to replay: choose the contracts and leverage of one of its research runs.",
};

/** The replay found nearest `wallet` and whether it is within the tolerance, or null without one. */
function nearestReplay(evidence: LiveEvidenceRead | null, wallet: string | null) {
  const found = evidence?.state === "found" ? evidence : null;
  if (!found?.replays.length || wallet === null) return null;
  const nearest = found.replays.reduce((best, row) => Math.abs(Number(row.balance) - Number(wallet)) < Math.abs(Number(best.balance) - Number(wallet)) ? row : best);
  return { balance: nearest.balance, near: Math.abs(Number(nearest.balance) - Number(wallet)) <= Number(found.tolerance) * Number(wallet) };
}

/** What a replay from the wallet came to, as a sentence. */
function attempt(item: LiveWalletReplay): string {
  const from = `sealed run ${item.trialId} from ${item.balance} USDT`;
  if (item.state === "replaying") return `Live is replaying ${from} on the execution image. It can take a while; this row updates on its own.`;
  if (item.state === "passed") return `Replayed ${from}: its audit passed${item.annualReturn != null && item.maxDrawdown != null ? `, ${percent(item.annualReturn)} a year, drawdown ${percent(item.maxDrawdown)}` : ""}.`;
  if (item.state === "invalid") return `The replay of ${from} did not pass its audit (${item.problems.join(", ") || "no reason given"}); it backs no run.`;
  return `Live could not replay ${from}: ${item.reason ?? "no reason given"}.`;
}

/** The balance a replay from `wallet` starts at: the wallet to the cent below (live/wallet_replay.py balance). */
export const replayBalance = (wallet: string) => (Math.floor(Number(wallet) * 100 + 1e-9) / 100).toFixed(2);

/** Whether the row offers a replay from `wallet`: the wallet is read, no replay is near it, and none is running. */
export const walletAction = (evidence: LiveEvidenceRead | null, wallet: string | null): boolean =>
  wallet !== null && (evidence?.state === "found" || evidence?.state === "missing") && !nearestReplay(evidence, wallet)?.near
  && !(evidence.wallet ?? []).some((item) => item.state === "replaying");

/** The row: required once evidence is found or a replay was asked for (`closed`/`notYet`: why nothing is compared). */
export function walletRow(evidence: LiveEvidenceRead | null, wallet: string | null, closed: string | null): LaunchRow {
  const found = evidence?.state === "found" ? evidence : null, tolerance = Number(found?.tolerance ?? evidence?.tolerance ?? 0);
  const nearest = nearestReplay(evidence, wallet), attempts = evidence?.wallet ?? [], last = attempts.at(-1);
  const refused = evidence?.walletRefusal ? REFUSED[evidence.walletRefusal] ?? `Live refused the replay (${evidence.walletRefusal}).` : null;
  const said = [last && !nearest?.near ? attempt(last) : null, refused].filter(Boolean).join(" ");
  return { id: "near", label: "Replay at wallet", source: "Replay evidence and the wallet", editable: false, required: Boolean(found) || attempts.length > 0,
    value: nearest ? nearest.balance : null, unit: nearest ? "USDT" : null,
    mark: !found && !attempts.length ? "shown" : wallet === null || last?.state === "replaying" ? "wait" : nearest?.near ? "pass" : "fail",
    reason: !found && !attempts.length ? closed ?? (evidence?.state === "missing" && wallet !== null
        ? `No replay of the candidate on these contracts. Live can replay its sealed run from the ${wallet} USDT wallet.`
        : "Compared once replay evidence of the candidate on these contracts is found.")
      : wallet === null ? `A replay must start within ${percent(tolerance)} of the wallet; compared after the account check.`
      : nearest?.near ? `Within ${percent(tolerance)} of the wallet.${last?.state === "passed" ? ` ${attempt(last)}` : ""}`
      : said || `No replay started within ${percent(tolerance)} of the ${wallet} USDT wallet. Live can replay the candidate's sealed run from it.` };
}

/** The replays a prepared run records, as a key: a run prepared before one was added records none of it. */
export const evidenceKey = (evidence: LiveEvidenceRead | null | undefined): string =>
  evidence?.state === "found" ? evidence.replays.map((row) => `${row.trialId}@${row.balance}`).sort().join() : "";
