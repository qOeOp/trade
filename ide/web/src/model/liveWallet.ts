// The launch page's "Replay at wallet" row (engine/live_venue.py require_evidence): a run starts only near a replay of
// its source, within the tolerance of the USDT wallet the account check reads. A sealed research run starts at the
// research balance, so the serving Live control replays one from the wallet when asked (live/wallet_replay.py): the
// row compares, offers that replay, and says how it went.
import type { LaunchRow } from "./liveLaunch";
import type { LiveEvidenceRead, LiveWalletReplay } from "./liveTrading";

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;
const REFUSED: Record<string, string> = {
  LIVE_REPLAY_BUSY: "Live is replaying another candidate or balance; ask again once it ends.",
  LIVE_REPLAY_BASE_MISSING: "No passed sealed run of this candidate on these contracts at this leverage to replay: choose the contracts and leverage of one of its research runs.",
};

/** The replay found nearest `wallet` and whether it is within the tolerance, or null without one. */
export function nearestReplay(evidence: LiveEvidenceRead | null, wallet: string | null) {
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
