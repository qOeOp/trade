import type { LiveCandidateDto, LiveEvidenceReadDto, LiveHomeDto, LiveRunDto } from "../lib/liveTradingDto";
import { placed, type Place } from "../lib/place";
import { heldAlert, heldNotice } from "./liveHeld";
import { REFUSAL_WORDS } from "../lib/liveRefusals";
import { refusalText } from "./liveLaunchText";
import type { LiveAccountCheck, LiveEvidenceRead, LiveFact, LiveRun, LiveSource, LiveTradingView } from "./liveTrading";

const yesNo = (value: boolean | null | undefined) => value == null ? null : value ? "Yes" : "No";
const fact = (label: string, value: string | null, format?: LiveFact["format"]): LiveFact => ({ label, value, ...format ? { format } : {} });
// The host states of an ended run (live/runs.py ENDED; live/README.md): no runner is left to stop. An
// unresolved run is not one, since its recovery begins with a stop.
const ENDED = new Set(["clean_stopped", "reconciled_flat", "venue_flat", "not_armed", "preflight_complete", "preflight_failed"]);

function accountCheck(run: LiveRunDto): LiveAccountCheck | null {
  if (run.host.mode !== "preflight") return null;
  const readNs = run.evidence.find((item) => item.source === "host")?.read_ns;
  const date = new Date(readNs ? Number(readNs) / 1_000_000 : NaN);
  return {
    state: run.host.state === "preflight_complete" && run.host.exit_code === 0 ? "passed"
      : run.host.state === "preflight_failed" ? "failed" : run.host.state === "running" ? "running" : "unknown",
    readAt: Number.isFinite(date.getTime()) ? date.toISOString() : null, code: run.host.refusal ?? null,
  };
}

/** The equity the run armed with and its minute results as the account the chart draws (that plus the result), by
 *  time in seconds. */
const number = (v: string | null | undefined) => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));

function equityOf(run: LiveRunDto): LiveRun["equity"] {
  const budget = Number(run.brake?.start ?? NaN);
  if (!run.minute_results || !(budget > 0)) return null;
  return { budget, minutes: run.minute_results.map(([ns, result]) => [Math.floor(Number(ns) / 1e9), result === null ? null : budget + Number(result)] as const) };
}

// Why the entry gate is closed (engine/live_connection.py; live/views.py GATE_REASONS), as Telegram words them
// (tests/live/test_gate_reasons.py).
const GATE_TEXT: Record<string, string> = {
  disconnected: "connection lost", unverified: "checking the account with Binance", unknown_orders: "an ended order still working at Binance",
  bars_missing: "a bar is missing", account_mode: "account modes changed", foreign: "a position or order that is not this run's",
  contract_status: "contract not trading",
};
// A process of the run ends at these, and the next one starts closed until it warms up (engine.live).
const PROCESS_ENDS = new Set(["interrupted", "rewarming", "resuming", "finishing"]);

type Moment = { ns: bigint; kind: "gate" | "restart"; event: string; reasons: readonly string[]; held: boolean | null };

function moments(run: LiveRunDto): Moment[] {
  return [...(run.gate ?? []).map((row) => ({ ns: BigInt(row.observed_ns), kind: "gate" as const, event: row.event, reasons: row.reasons, held: null })),
    ...(run.restarts ?? []).map((row) => ({ ns: BigInt(row.observed_ns), kind: "restart" as const, event: row.event, reasons: [], held: row.held }))]
    .sort((a, b) => (a.ns < b.ns ? -1 : a.ns > b.ns ? 1 : 0));
}

/** A running run's entry gate now: closed until its latest start warms up (or while it holds an inherited position),
 *  then closed for each reason the gate gave since, until it reopened. A contract that does not trade closes entries on
 *  itself alone. */
function entriesOf(run: LiveRunDto): LiveRun["entries"] {
  if (run.host.state !== "running" || run.host.mode !== "run" || !run.restarts) return null;
  let warmed = false, held = false, finishing = false;
  const closed = new Set<string>();
  for (const moment of moments(run)) {
    if (moment.kind === "restart" && PROCESS_ENDS.has(moment.event)) { warmed = false; held = moment.event === "resuming" && moment.held === true; finishing = moment.event === "finishing"; closed.clear(); }
    else if (moment.kind === "restart" && moment.event === "warmup") { warmed = true; held = false; }
    else if (["entries_closed", "connection_lost", "entries_checking"].includes(moment.event)) moment.reasons.forEach((reason) => closed.add(reason));
    else if (moment.event === "foreign_gone") { closed.clear(); moment.reasons.forEach((reason) => closed.add(reason)); }
    else if (moment.event === "entries_opened") closed.clear();
  }
  if (finishing) return { open: false, text: "Closed · finishing its stop" };
  if (held) return { open: false, text: "Closed · inherited position" };
  if (!warmed) return { open: false, text: "Closed · warming up" };
  closed.delete("contract_status");
  // Binance's own status (SETTLING, DELIVERED, ...) tells a pause from a contract that will not trade again.
  const halted = run.halted ?? [], named = halted.map((row) => row.status ? `${row.symbol} (${row.status})` : row.symbol).join(", ");
  if (halted.length > 0 && run.symbols?.every((symbol) => halted.some((row) => row.symbol === symbol))) closed.add("contract_status");
  if (closed.size === 0) return { open: true, text: halted.length > 0 ? `Open · not on ${named}` : "Open" };
  const reasonText = (reason: string) => reason === "contract_status" ? `${GATE_TEXT[reason]}: ${named}` : GATE_TEXT[reason] ?? reason.replaceAll("_", " ");
  return { open: false, text: `Closed · ${[...closed].map(reasonText).join(", ")}` };
}

/** The latest entries_opened after a lost connection: when Binance and the run agreed again. */
const reconnectOf = (run: LiveRunDto) => [...run.gate ?? []].reverse().find((row) => row.event === "entries_opened" && row.reasons.includes("disconnected"))?.observed_ns ?? null;

function comparedOf(run: LiveRunDto): LiveRun["compared"] {
  const record = run.compare;
  if (!record) return null;
  const failures = record.failures ?? 0, day = record.day;
  switch (record.state) {
    case "done": {
      const unexplained = record.unexplained_count ?? 0, decisions = record.measures?.groups;
      return { day, text: `${unexplained}${decisions === undefined ? "" : ` of ${decisions}`} unexplained`, attention: unexplained > 0 };
    }
    case "waiting": return { day, text: "waiting for the market", attention: false };
    case "running": return { day, text: "comparing", attention: false };
    case "empty": return { day, text: "nothing traded", attention: false };
    default: return { day, text: `failed (${record.code ?? "unknown"})${failures > 1 ? `, ${failures} days running` : ""}`, attention: failures > 1 };
  }
}

/** The facts of a run that keeps running (design §3.10): how long it has traded, its latest warm-up, its entries,
 *  its last reconnect, its latest comparison with a replay and a failed hourly check of its key that no pass followed
 *  (live/control.py check_key_locked; the run goes on). */
function continuityOf(run: LiveRunDto, entries: LiveRun["entries"], compared: LiveRun["compared"]): LiveFact[] {
  const warmups = (run.restarts ?? []).filter((row) => row.event === "warmup"), key = run.key_checks?.at(-1);
  const since = warmups[0]?.observed_ns ?? null;
  // an ended run trades no longer: the time since its start would go on growing
  return [ENDED.has(run.host.state ?? "") ? fact("Trading from", since, "nanoseconds") : fact("Trading for", since, "since"), fact("Latest warm-up", warmups.at(-1)?.observed_ns ?? null, "nanoseconds"),
    { ...fact("Entries", entries?.text ?? null), attention: entries?.open === false }, fact("Last reconnect", reconnectOf(run), "nanoseconds"),
    { ...fact("Replay", compared ? `${compared.day} · ${compared.text}` : null), attention: compared?.attention ?? false },
    ...key?.event === "key_check_failed" ? [{ ...fact("API key", refusalText(key.code ?? undefined)), attention: true }] : []];
}

/** The run's contracts' marks at its own environment's venue, as numbers to six significant figures (Binance's mark
 *  carries eight decimals, finer than any tick); none for a contract the control left out. */
function marksOf(run: LiveRunDto, marks: LiveHomeDto["marks"]): Record<string, number> {
  const found = run.config.environment ? marks?.[run.config.environment] ?? {} : {};
  return Object.fromEntries((run.symbols ?? []).flatMap((symbol) => {
    const mark = number(found[symbol]?.mark);
    return mark === null ? [] : [[symbol, Number(mark.toPrecision(6))]];
  }));
}

/** Preserve source distinctions and unknowns; no fill aggregation or account-state inference. */
export function liveRunPresentation(run: LiveRunDto, review?: LiveRunDto, marks?: LiveHomeDto["marks"], machine: Place = null): LiveRun {
  const candidate = run.candidate, account = run.account, entries = entriesOf(run), compared = comparedOf(run), open = !ENDED.has(run.host.state ?? "");
  return {
    environment: run.config.environment, id: placed(machine, run.run_id), candidate: candidate.strategy_id ? `${candidate.strategy_id}${candidate.revision === null ? "" : `@${candidate.revision}`}` : "Candidate unknown",
    sourceHash: run.source.source_sha256, entryClass: run.source.entry_class,
    runtimeDigest: run.runtime.digest, symbols: run.symbols, accountCheck: accountCheck(run), mode: run.host.mode,
    observedNs: { account: account?.observed_ns ?? null, terminal: run.terminal?.observed_ns ?? null }, running: run.host.state === "running", ended: ENDED.has(run.host.state ?? ""),
    stopRequested: run.stop_requested === true,
    brake: { ratio: number(run.config.drawdown_brake), start: number(run.brake?.start), peak: number(run.brake?.peak) },
    config: [fact("Drawdown brake", run.config.drawdown_brake), fact("Equity at start (USDT)", run.brake?.start ?? null),
      fact("Highest equity (USDT)", run.brake?.peak ?? null), fact("Duration (seconds)", run.config.duration_seconds),
      fact("Leverage", run.config.leverage),
      fact("Environment", run.config.environment === "demo" ? "Demo (Binance Demo Trading)" : run.config.environment === "live" ? "Live (real account)" : null)],
    host: [fact("State", run.host.state), fact("Mode", run.host.mode), fact("Account custody held", yesNo(run.host.account_owned)), fact("Exit code", run.host.exit_code === null ? null : String(run.host.exit_code))],
    execution: [fact("Native terminal", run.terminal?.event ?? null), fact("Source failed", yesNo(run.terminal?.source_failed)), fact("Terminal observed", run.terminal?.observed_ns ?? null, "nanoseconds")],
    account: account ? [fact("Observed", account.observed_ns, "nanoseconds"), fact("Trading enabled", yesNo(account.can_trade)), fact("Hedge mode", yesNo(account.hedge_mode)),
      fact("Multi-asset mode", yesNo(account.multi_assets)), fact("USDT wallet", account.usdt_wallet), fact("USDT available", account.usdt_available),
      fact("Recorded venue-flat check", account.venue_flat === true ? "Flat at this observation" : null)] : [],
    ending: [fact("Stop requested", yesNo(run.stop_requested)), fact("Custody released", yesNo(run.custody.released)), fact("Release reason", run.custody.release_reason), fact("Archived", yesNo(run.custody.archived))],
    evidence: run.evidence.map((item) => ({ source: item.source, observedNs: item.observed_ns, readNs: item.read_ns, complete: item.complete, state: item.state })),
    venue: account ? { canTrade: account.can_trade, hedgeMode: account.hedge_mode, multiAssets: account.multi_assets,
      wallet: account.usdt_wallet, available: account.usdt_available } : null,
    hostState: run.host.state, accountOwned: run.host.account_owned, heldNotice: open ? heldNotice(run.restarts ?? []) : null, heldAlert: open ? heldAlert(run.restarts ?? []) : null,
    entries, compared, continuity: run.host.mode === "run" ? continuityOf(run, entries, compared) : [],
    orders: run.orders, positions: run.positions, failures: run.failures, equity: equityOf(run), review: review?.review ?? null, reviewError: review?.review_error?.code ?? null,
    marks: marksOf(run, marks),
  };
}

const credentialsOf = (items: LiveHomeDto["credentials"]["live"], machine: Place) => items.map((item) => ({ ref: item.credential_ref,
  savedAt: item.observed_ns, selected: item.selected, available: item.available, removed: item.removed, runIds: item.referenced_runs.map((id) => placed(machine, id)) }));

export function liveHomePresentation(home: LiveHomeDto, reviews: ReadonlyMap<string, LiveRunDto>, machine: Place = null): LiveTradingView {
  const unavailable = home.write_reason === "LIVE_RELEASE_UNAVAILABLE"
    ? "The Live service cannot currently confirm that it is ready to accept new actions. Wait, then refresh observations. (LIVE_RELEASE_UNAVAILABLE)"
    : home.write_reason ? REFUSAL_WORDS[home.write_reason] ?? home.write_reason : "Live actions are unavailable in this deployment.";
  return {
    availability: "ready", notice: home.write_enabled ? null : unavailable,
    reason: home.write_enabled ? null : home.write_reason ?? "LIVE_WRITE_DISABLED",
    credentials: { live: credentialsOf(home.credentials.live, machine), demo: credentialsOf(home.credentials.demo, machine) }, keysOnHost: home.execution_only === true,
    planFields: [
      // Shown and typed as a percentage; the server takes a fraction (state/liveTrading.ts).
      { id: "drawdown_brake", label: "Drawdown brake", value: String(Math.round(Number(home.defaults.drawdown_brake) * 1e6) / 1e4) },
      { id: "duration_seconds", label: "Duration (seconds)", value: home.defaults.duration_seconds === null ? "" : String(home.defaults.duration_seconds) },
      { id: "leverage", label: "Leverage", value: home.defaults.leverage },
    ],
    runs: home.runs.map((run) => liveRunPresentation(run, reviews.get(run.run_id), home.marks, machine)), requests: [],
    notify: { configured: home.notify.configured, lastSentNs: home.notify.last_sent_ns,
      lastError: home.notify.last_error ? { code: home.notify.last_error.code, atNs: home.notify.last_error.at_ns } : null, dropped: home.notify.dropped },
  };
}

/** The launch page's candidate as Live read it (live/control.py candidate): the read, or why there is none (absent: the
 *  control refused it as no runnable candidate), with its evidence on the chosen contracts once asked. */
export function liveSourcePresentation(candidate: string, read: LiveCandidateDto | "reading" | "absent" | "unknown",
  evidence: LiveEvidenceRead | null): LiveSource {
  return typeof read === "string" ? { candidate, read, sourceHash: null, entryClass: null, lastSymbols: null, lastLeverage: null, pool: false, outside: null, stopped: null, evidence: null }
    : { candidate, read: "found", sourceHash: read.source_sha256, entryClass: read.entry_class, lastSymbols: read.last_symbols, lastLeverage: read.last_leverage, pool: read.pool, outside: read.outside, stopped: read.not_trading && Object.keys(read.not_trading), evidence };
}

export const liveEvidencePresentation = (found: LiveEvidenceReadDto, walletRefusal: string | null = null): LiveEvidenceRead => ({ state: found.state, tolerance: found.tolerance,
  replays: found.replays.map((row) => ({ trialId: row.trial_id, balance: row.starting_balance_usdt })), walletRefusal,
  wallet: (found.wallet_replays ?? []).map((item) => ({ trialId: item.trial_id, balance: item.starting_balance_usdt, state: item.state, reason: item.reason,
    problems: item.problems.map((problem) => typeof problem === "string" ? problem : problem.code ?? "unnamed"),
    annualReturn: item.headline?.annual_return ?? null, maxDrawdown: item.headline?.mark_max_drawdown ?? null })) });
