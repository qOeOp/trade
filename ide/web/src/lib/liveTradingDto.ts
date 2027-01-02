import type { RuntimeFailure } from "./journal";

/** Frozen HTTP projections. Native event rows are observations, never a browser order ledger. */
export type LiveReply<T> = { ok: true; data: T } | { ok: false; error: { code: string; message: string }; request_id?: string };
/** A command Live did: its request ID and action, and the run or key it names (live/control.py execute). */
export type LiveWriteReply = { request_id: string; action: string; run_id?: string; credential_ref?: string; environment?: LiveEnvironment };
/** A Live run's Binance environment (live/configuration.py ENVIRONMENTS): the real account, or Binance Demo Trading,
 *  its own account, keys, order book and prices. Each keeps its own saved keys (live/credentials.py). */
export type LiveEnvironment = "live" | "demo";
type LiveCredentialDto = {
  credential_ref: string; observed_ns: string; selected: boolean; removed: boolean; available: boolean; referenced_runs: string[];
};
/** Whether a Paper run of the candidate's source on chosen contracts reconciles with its replay, as the serving control
 *  last compared (live/control.py paper_view, GET /candidates/<id>/<rev>/paper/<SYM,SYM>). Preparation asks it again. */
export type LivePaperReadDto = { state: "checking" | "reconciled" | "unreconciled" | "failed"; paper_id: number | null; reasons: string[]; source_sha256: string };
/** A candidate's closing history test at the research head, as preparation reads it (live/control.py history_view,
 *  GET /candidates/<id>/<rev>/history). Preparation checks it again. */
export type LiveHistoryReadDto = {
  state: "passed" | "falsified" | "undecided"; line: string | null; candidate: string | null; judged_on: string | null;
  missing: string[]; research_at: string;
};
/** A candidate's replay evidence on chosen contracts at a leverage at the research head, as the serving control reads it
 *  ahead of preparation (live/control.py Evidence, GET /candidates/<id>/<rev>/evidence/<LEVERAGE>/<SYM,SYM>).
 *  Preparation checks it again. */
export type LiveEvidenceReadDto = {
  state: "checking" | "found" | "missing" | "unknown";
  replays: { trial_id: number; starting_balance_usdt: string }[]; tolerance: string; research_at: string;
  /** live/wallet_replay.py WalletReplays.view: the control's replays from a wallet, oldest first. */
  wallet_replays?: { trial_id: number; starting_balance_usdt: string; state: "replaying" | "passed" | "invalid" | "failed";
    problems: ({ code?: string } | string)[]; reason: string | null; headline: { annual_return?: number | null; mark_max_drawdown?: number | null } | null }[];
};
/** The candidate at the research head as a run of it would be prepared now (live/control.py candidate,
 *  GET /candidates/<id>/<rev>), the contracts of its last research replay the current month's universe holds
 *  (or that universe whole when it replayed the pool, `pool`) and Binance trades, which the page offers, and the rest (`outside`; `not_trading`: Binance's status), as Paper offers them. */
export type LiveCandidateDto = {
  candidate: string; research_at: string; source_sha256: string; entry_class: string; last_symbols: string[] | null; pool: boolean;
  /** The leverage that replay traded at; null without one. */
  last_leverage: string | null;
  outside: string[] | null; not_trading: Record<string, string> | null;
};
type LiveEvidenceDto = {
  source: string; observed_ns: string | null; read_ns: string; complete: boolean;
  /** "cut": a journal whose final line is cut short (live/views.py Cut). */
  state: "complete" | "missing" | "invalid" | "cut" | "changed" | "unknown";
};
export type LiveEventRow = {
  event_type: string; observed_ns: string | null;
  /** Its line in the run's journal (live/views.py): unique among the run's rows, and the same in every read. */
  event_ref: { source: string; cursor: string };
  /** An order's state when the control read the journal, the same on each of its rows (live/views.py _entity): whether it
   *  has not ended, and the quantity its fills left. A control of another release may not say `open`. */
  open?: boolean; left?: string | null;
  client_order_id?: string | null; position_id?: string | null;
  instrument_id?: string | null; trade_id?: string | null;
  quantity?: string | null; last_qty?: string | null; last_px?: string | null; price?: string | null; trigger_price?: string | null;
  avg_px_open?: string | null; signed_qty?: string | null; ts_event?: string | null;
  order_side?: "BUY" | "SELL" | null; side?: "LONG" | "SHORT" | "FLAT" | null; order_type?: string | null;
};
type Candidate = { strategy_id: string | null; revision: string | null };
export type LiveReviewDto = {
  research_at: string; candidate: Omit<Candidate, "revision"> & { revision: string | number | null }; source_sha256: string; entry_class: string;
  evidence: readonly { trial_id: number; starting_balance_usdt: string; image_ref: string }[];
};
export type LiveRunDto = {
  run_id: string; source: { source_sha256: string | null; entry_class: string | null }; candidate: Candidate;
  runtime: { digest: string | null }; symbols: string[] | null;
  config: { environment: LiveEnvironment | null; drawdown_brake: string | null; duration_seconds: string | null; leverage: string | null };
  host: { state: string | null; mode: "preflight" | "run" | "reconcile" | null; account_owned: boolean | null; exit_code: number | null;
    /** A failed account check's refusal code, from its kept output (live/views.py _refusal); null when not known. */
    refusal: string | null };
  stop_requested: boolean | null;
  terminal: { event: "clean_stop" | "reconciled_flat" | "venue_flat" | "reconcile_stopped" | "unresolved"; observed_ns: string | null; source_failed: boolean | null } | null;
  custody: { released: boolean | null; release_reason: "never_armed" | "native_and_venue_flat" | "venue_flat" | null; archived: boolean | null };
  account: {
    observed_ns: string | null; can_trade: boolean | null;
    hedge_mode: boolean | null; multi_assets: boolean | null; usdt_wallet: string | null; usdt_available: string | null; venue_flat: true | null;
  } | null;
  orders: LiveEventRow[] | null; positions: LiveEventRow[] | null; evidence: LiveEvidenceDto[]; complete: boolean;
  /** The equity the run armed with, its highest equity and the drawdown brake once it fired (engine/live_brake.py). */
  brake: { start: string | null; peak: string | null; fired: { equity: string | null; peak: string | null; drawdown: string | null; observed_ns: string | null } | null } | null;
  /** The run's result at each minute's first mark and when it stopped, [minute_ns, result] (live/views.py). */
  minute_results: [string, string | null][] | null;
  /** Interruptions and starts again of the same run (live/views.py _restarts). A held start's verdict rows
   *  (held_covered, held_uncovered) also say what its account read shows of the stops at Binance (_held_verdict).
   *  `text` is what a held start and each verdict tell the user, after the run's name; a control of another release may
   *  send none. */
  restarts: { event: string; observed_ns: string; held: boolean | null; settled?: boolean; finding?: boolean; text?: string; holding?: number | null;
    uncovered?: { symbol: string | null; side: string | null; position: string | null; stops: string | null }[];
    entries?: number; entries_kept?: boolean; unreadable?: boolean }[] | null;
  /** The entry gate's events (live/views.py _gate): when entries closed, why, when they reopened, and entries denied alone. */
  gate: { event: string; observed_ns: string; reasons: string[]; symbol?: string | null; held?: boolean | null; status: string | null }[] | null;
  /** The contracts entries are closed on because they do not trade, whatever the gate says of the run (live/views.py). */
  halted: { symbol: string; status: string | null }[] | null;
  /** The control's hourly checks of the run's key that failed, and a pass after one (live/views.py _key_checks). */
  key_checks: { event: "key_check_failed" | "key_check_passed"; code: string | null; observed_ns: string }[] | null;
  /** The control's latest daily comparison with a replay (live/daily.py). */
  compare: LiveCompareDto | null;
  /** The strategy's runtime failure receipts, as a paper run's (live/views.py _failures); null when unreadable. */
  failures: RuntimeFailure[] | null;
  review?: LiveReviewDto | null; review_error?: { code: string } | null;
};
type LiveCompareDto = {
  day: string; state: "running" | "done" | "waiting" | "failed" | "empty"; code?: string | null; failures?: number;
  unexplained_count?: number; unexplained_week?: number; measures?: { groups?: number } | null;
};
export type LiveHomeDto = {
  availability: "ready"; write_enabled: boolean; write_reason: string | null;
  /** The remote host's Live control only executes: a first start and a notification change name its passphrase. */
  execution_only?: boolean;
  credentials: Record<LiveEnvironment, LiveCredentialDto[]>; runs: LiveRunDto[];
  /** A run's settings as the page starts them: no duration runs until stopped; the brake can only be tighter; the
   *  leverage is the user's to change, and must equal each contract's at Binance. */
  defaults: { environment: LiveEnvironment; drawdown_brake: string; duration_seconds: number | null; leverage: string };
  /** Telegram notification status; never the bot token or chat. */
  notify: LiveNotifyDto;
  /** The contracts' fresh mark prices of the runs not yet ended at each environment's venue (live/prices.py). */
  marks?: Partial<Record<LiveEnvironment, Record<string, { mark: string; observed_ns: string }>>>;
};
type LiveNotifyDto = { configured: boolean; last_sent_ns: string | null; last_error: { code: string; at_ns: string | null } | null; dropped: number };
