import { placeOf } from "../lib/place";
import type { HeldAlert } from "./liveHeld";
import type { LiveRequest } from "../lib/liveTradingCommands";
import type { LiveEnvironment, LiveEventRow, LiveEvidenceReadDto, LiveReviewDto, LiveRunDto } from "../lib/liveTradingDto";
import type { RuntimeFailure } from "../lib/journal";
export type { LiveRequest } from "../lib/liveTradingCommands";
export type { LiveEnvironment } from "../lib/liveTradingDto";
export const ENVIRONMENT_NAMES: Record<LiveEnvironment, string> = { live: "Live", demo: "Demo" };

/** Non-persistent presentation values. The transport maps the frozen API DTOs into these;
 * this is not a backend schema and contains no venue credential or private path. */
/** `since`: a time in ns shown as how long ago and when; `attention`: shown in the misses colour. */
/** A Live launch row (model/liveLaunch.ts builds them). */
/** pass / fail: a condition and its answer; wait: a condition not answered yet; shown: a value with no condition. */
export type Mark = "pass" | "fail" | "wait" | "shown";
export type LaunchRow = {
  id: string; label: string; value: string | null; unit?: string | null; mono?: boolean;
  span?: boolean; // the value is whole seconds, drawn in SPAN_UNITS
  // The value is a list of contracts: where it comes from, and the list it started from with its name.
  contracts?: { from: string | null; offered: readonly string[]; list: string };
  source: string; // where the value comes from, as the page says it; empty for a value the user types here
  editable: boolean; mark: Mark;
  // reading: something is being read for it now (beside its last answer while that is read again); silent: what would
  // answer it does not. Neither: a row without an answer waits for the user or for another row.
  asked?: "reading" | "silent";
  required: boolean; // whether starting needs this row to have a value and pass; one that is not (a reading) is shown only
  reason: string | null; // why it fails or waits, and who can change that; or a note on a passing or shown value
};
export type LiveFact = { label: string; value: string | null; format?: "nanoseconds" | "since"; attention?: boolean };
export type LiveEvidence = { source: string; observedNs: string | null; complete: boolean | null; readNs?: string; state?: string };
/** Replay evidence of a candidate on chosen contracts, read ahead of preparation. */
/** Whether a sealed Paper run of the source on the contracts matches its replay, as the serving Live control last
 *  compared (live/reconcile.py): checking until it knows, failed when the comparison or the read failed (said in reasons),
 *  unknown while it does not answer. `asking`, here and below: it is being read now, its last answer kept. */
export type LivePaperRead = { asking?: boolean; state: "checking" | "reconciled" | "unreconciled" | "failed" | "unknown"; paperId: number | null; reasons: readonly string[] };
/** The candidate's closing history test as preparation reads it (report.history.decision): passed or falsified on
 *  `line`; undecided with what it lacks; checking or unknown before an answer. */
export type LiveHistoryRead = {
  asking?: boolean;
  state: "checking" | "passed" | "falsified" | "undecided" | "unknown"; line: string | null; judgedOn: string | null;
  missing: readonly string[];
};
export type LiveEvidenceRead = { asking?: boolean; state: LiveEvidenceReadDto["state"]; replays: readonly { trialId: number; balance: string }[]; tolerance: string;
  /** The serving control's replays from a wallet (live/wallet_replay.py), oldest first, and its refusal of the last ask. */
  wallet?: readonly LiveWalletReplay[]; walletRefusal?: string | null };
/** One replay of a sealed run from a wallet's balance: replaying, passed (its audit), invalid (it did not), or failed
 *  (it could not run); its audit's problem codes, why it failed, and its headline when it passed. */
export type LiveWalletReplay = { trialId: number; balance: string; state: NonNullable<LiveEvidenceReadDto["wallet_replays"]>[number]["state"];
  problems: readonly string[]; reason: string | null; annualReturn: number | null; maxDrawdown: number | null };
/** The version selected in the research graph as Live reads it at the research head, for the launch page; preparation
 *  reads it again. `read`: reading (no answer yet), found, absent (no candidate Live can run) or unknown (no answer). */
export type LiveSource = {
  asking?: boolean; candidate: string; read: "reading" | "found" | "absent" | "unknown"; sourceHash: string | null; entryClass: string | null;
  /** The contracts of its last research replay the current month's universe holds and Binance trades, which the page
   *  offers, and the others (`outside` that month, `stopped` at Binance); null when it has none, or not read. */
  lastSymbols: readonly string[] | null;
  /** The leverage that replay traded at, which the page offers; null when it has none, or not read. */
  lastLeverage: string | null;
  /** That replay ran on the pool, so `lastSymbols` is the current month's pool, or the replay's own contracts while `outside` is null. */
  pool: boolean;
  outside: readonly string[] | null;
  stopped: readonly string[] | null;
  /** Its replay evidence on the chosen contracts; null until they are valid and asked about. */
  evidence: LiveEvidenceRead | null;
  /** Its Paper reconciliation on those contracts; null until it is asked. */
  paper?: LivePaperRead | null;
  /** Its line's closing history test; null until it is asked. */
  history?: LiveHistoryRead | null;
  /** This version's Paper run that is not sealed yet, if the Paper listing has one. */
  paperActive?: { paperId: number; same: boolean } | null;
};
export type LiveCredential = {
  ref: string; savedAt: string | null; selected: boolean; available: boolean | null; runIds: readonly string[]; removed?: boolean;
};
/** Telegram notifications: whether a bot token and its chat are saved, the last delivery and the last failure. */
export type LiveNotify = { configured: boolean; lastSentNs: string | null; lastError: { code: string; atNs: string | null } | null; dropped: number };
type LivePlanField = { id: string; label: string; value: string };
/** `code`: why a failed check refused, once Live has kept its output; null otherwise. */
export type LiveAccountCheck = { state: "running" | "passed" | "failed" | "unknown"; readAt: string | null; code: string | null };
export type LiveRun = {
  /** Its machine does not answer now: these are the last facts it gave. */
  silent?: boolean;
  /** The Binance environment it trades (null: its manifest does not say); a demo run is never the real account. */
  environment: LiveEnvironment | null;
  /** With its machine (lib/place.ts placed). */
  id: string; candidate: string; sourceHash: string | null; entryClass: string | null;
  runtimeDigest: string | null; symbols: readonly string[] | null; config: readonly LiveFact[];
  host: readonly LiveFact[]; execution: readonly LiveFact[]; account: readonly LiveFact[];
  ending: readonly LiveFact[]; evidence: readonly LiveEvidence[];
  accountCheck: LiveAccountCheck | null;
  /** What the run's process does: "run", "reconcile", "preflight" (an account check), null while only prepared. */
  mode: LiveRunDto["host"]["mode"];
  /** The account as its latest observation reports it (null fields: unknown), for the launch page's account rows. */
  venue?: { canTrade: boolean | null; hedgeMode: boolean | null; multiAssets: boolean | null; wallet: string | null; available: string | null } | null;
  /** The host's own state ("running", "unresolved", …) and whether the run holds the account slot. */
  hostState?: string | null; accountOwned?: boolean | null;
  /** Set while the latest start holds around a position or orders it inherited: what its latest check of the stops at
   *  Binance shows (model/liveHeld.ts). */
  heldNotice?: string | null;
  /** Set when that check did not pass: the status word and hue that say so (model/liveHeld.ts heldAlert). */
  heldAlert?: HeldAlert | null;
  /** A running run's entries: open, or closed and why (model/liveTradingMap.ts entriesOf); null once it ended. */
  entries?: { open: boolean; text: string } | null;
  /** The control's latest daily comparison with a replay: its day and its result in words; null before the first. */
  compared?: { day: string; text: string; attention: boolean } | null;
  /** How the run has kept running: since when it trades, its warm-up, entries, last reconnect, latest comparison. */
  continuity?: readonly LiveFact[];
  /** When the account was observed and the run's native terminal event, as ns; whether it executes now. */
  observedNs: { account: string | null; terminal: string | null }; running: boolean;
  /** The host reports the run ended, so Request stop has nothing to stop. */
  ended: boolean;
  /** A stop was requested of the run. */
  stopRequested?: boolean;
  /** The drawdown brake as a fraction (0.15), the equity the run armed with and its highest equity so far, in USDT
   *  (engine/live_brake.py); null where not known. */
  brake?: { ratio: number | null; start: number | null; peak: number | null };
  orders?: readonly LiveEventRow[] | null; positions?: readonly LiveEventRow[] | null;
  /** The strategy's runtime failure receipts, as a paper run's; null when unreadable. */
  failures?: readonly RuntimeFailure[] | null;
  /** The account the run's chart draws: its budget and, a minute apart, budget plus its result at the venue's mark
   *  (null: unknown), by time in seconds; null when the budget or the results are unknown. */
  equity?: { budget: number; minutes: readonly (readonly [number, number | null])[] } | null;
  review?: LiveReviewDto | null; reviewError?: string | null;
  /** The latest mark price of each contract it trades at its own venue while it has not ended (live/prices.py), for the
   *  unrealised P&L and stop distances; a contract left out has no fresh mark. */
  marks?: Readonly<Record<string, number>>;
};
export type LiveTradingView = {
  availability: "unavailable" | "ready"; notice: string | null;
  /** Why new actions are refused now, as a code (not read yet, a failed read, or the service's write reason); null when they are
   *  accepted. The launch page words it plainly. */
  reason?: string | null;
  /** Each environment's saved key versions: saving or removing one never touches the other's. */
  credentials: Readonly<Record<LiveEnvironment, readonly LiveCredential[]>>; planFields: readonly LivePlanField[];
  runs: readonly LiveRun[]; requests: readonly LiveRequest[];
  notify?: LiveNotify | null;
  /** Its keys are typed on the host itself, not here: a remote machine's (live/control.py execution_only). */
  keysOnHost?: boolean;
};
/** Only explicit user interactions call these functions. No callbacks run on mount or refresh. */
export type LiveTradingActions = {
  /** Each answers with its request: `refused` carries Live's code and message (LIVE_CREDENTIAL_BUSY while a run of
   *  that environment still needs its key). */
  saveCredentials?: (input: { environment: LiveEnvironment; api_key: string; api_secret: string }) => Promise<LiveRequest>;
  removeCredential?: (ref: string, environment: LiveEnvironment) => Promise<LiveRequest>;
  /** `environment`: the run's Binance environment, bound to that environment's selected key. */
  prepare?: (input: { candidate: string; symbols: readonly string[]; environment: LiveEnvironment; values: Readonly<Record<string, string>> }) => Promise<LiveRequest>;
  /** Each resolves to the request as answered (or not), so a refusal can be said where it was asked. */
  preflight?: (runId: string) => void | Promise<LiveRequest | void>;
  /** `unread`: the other machines that do not answer and that the user says trade no run on this account. */
  start?: (runId: string, confirmRealOrders: string, unread?: readonly string[]) => void | Promise<LiveRequest | void>;
  stop?: (runId: string) => void | Promise<void>;
  reconcile?: (runId: string) => void | Promise<void>;
  /** Send again: a request that had no reply, with its same ID; null when this tab no longer holds it. */
  resend?: (requestId: string) => Promise<LiveRequest | null>;
  /** Telegram settings; each resolves to the refusal text, or null when it succeeded. */
  saveNotify?: (botToken: string) => Promise<string | null>;
  testNotify?: () => Promise<string | null>;
  removeNotify?: () => Promise<string | null>;
  refresh?: () => void | Promise<void>;
  inspect?: (runId: string) => void | Promise<void>;
};

// Made in the browser, not sent by Live (also LIVE_READING, LIVE_WRITE_DISABLED); shared/refusals.py lists none of them.
export const LIVE_UNAVAILABLE: LiveTradingView = {
  availability: "unavailable", reason: "LIVE_UNAVAILABLE",
  notice: "The Live service is not connected to this IDE. No request will be sent.",
  credentials: { live: [], demo: [] }, planFields: [], runs: [], requests: [],
};

/** The run an address names: by its machine and ID, or as its own host writes it (a Telegram message's link), by its ID. */
export const liveRunOf = (runs: readonly LiveRun[], id: string): LiveRun | null =>
  runs.find((run) => run.id === id) ?? runs.find((run) => placeOf(run.id).id === id) ?? null;

/** Why Live would refuse to reconcile `run` now (live/runs.py launch): its process still runs, or it ended; or null. */
export const reconcileRefusal = (run: Pick<LiveRun, "running" | "ended">) =>
  run.running ? "The run's process is still running; reconciliation opens once it ends."
    : run.ended ? "This run has ended; there is nothing left to reconcile." : null;
/** Every saved key version, of both environments (a run names its own by ID). */
export const allCredentials = (view: LiveTradingView) => [...view.credentials.live, ...view.credentials.demo];

/** The key a new run of `environment` binds: its selected version, if not removed. */
export const selectedCredential = (view: LiveTradingView, environment: LiveEnvironment) =>
  view.credentials[environment].find((item) => item.selected && !item.removed);

/** Whether `run` was prepared with exactly this candidate, these contracts and settings, so it can be started as it is. */
export function preparedWith(run: LiveRun, candidate: string, symbols: readonly string[], environment: LiveEnvironment,
  values: Readonly<Record<string, string>>): boolean {
  const config = Object.fromEntries(run.config.map((fact) => [fact.label, fact.value]));
  const brake = run.brake?.ratio ?? null, seconds = Number(values.duration_seconds || 0);
  return run.environment === environment && run.candidate === candidate && (run.symbols ?? []).join(",") === symbols.join(",")
    && brake !== null && Math.abs(brake * 100 - Number(values.drawdown_brake)) < 1e-9
    && (config["Duration (seconds)"] ?? null) === (seconds >= 1 ? String(seconds) : null) && config["Leverage"] === values.leverage;
}
