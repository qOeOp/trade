// The paper daemon (python -m cli.main paper serve) under /api/paper, reached through the page's own
// server. Its refusals are { code, message }, as the product's are. A POST carries the token the page's
// server put in the page, without which that server refuses it.
import { placed, placeOf, type Place } from "./place";
import { serviceApi } from "./transport";

type RunState = "running" | "stopping" | "ended" | "unsealed" | "sealed";
/** What a seal computes, from the journal so far (paper/serve.py readings). */
export type Readings = {
  /** The run's start after its warm-up, from the waiting event; null before it. */
  input_start_ns: number | null;
  total_return: number | null; max_drawdown: number; final_equity_usdt: string | null; funding_usdt: string;
  fills: number; orders_submitted: number; positions_closed: number; missing_bars: number; late_bars: number;
  /** Bars the runner took more than 2 s after it received them: its decisions lagged (derived, not in the seal). */
  handled_late_bars?: number;
  protection_gaps: number; started_ns: number | null; bars: number; last_bar_ns: number | null;
  starting_balance_usdt: string; equity: [number, number][];
  /** How often the strategy raised so far: the runner rewrites its records at each power of two, so the
   *  true count is below twice this; a sealed run's stream gives the final one. */
  exceptions: number;
};
/** The stored seal.json (crosscheck/run_journal.py readings). Its `status` is the grade it was sealed with; a run's
 *  current verdict is the listing's top-level `status` (model/ending.ts). */
export type Seal = {
  status: "complete" | "invalid"; reasons: string[]; total_return: number | null; max_drawdown: number;
  final_equity_usdt: string | null; fills: number; started_ns: number | null; stopped_ns: number | null;
  stop_reason: string | null; daily_returns: [string, number][]; positions_closed: number; starting_balance_usdt?: string;
  runner_exit_code?: number | null; bars?: number;
};
export type PaperRun = {
  /** The remote machine it is on, as the page read it there; none on this computer. */
  machine?: string;
  /** Set on a remote machine's run while that machine does not answer: when it last did (ms), so what the run shows is
   *  of then; `away` says why in words. */
  unread?: number; away?: string;
  paper_id: number; op_id?: string; candidate: string | null; source_sha256: string; symbols: string[]; state: RunState;
  created_at: string; image_ref: string; market_day: string; config: Record<string, unknown>;
  status: "complete" | "invalid" | null; reasons: string[] | null; total_return: number | null; max_drawdown: number | null;
  /** The listing leaves the equity path to the run's stream; it has the path's outline (at most 120 points,
   *  [minute ns, equity]) and the runner's last open positions and orders (null before its first state). */
  readings?: Omit<Readings, "equity"> & { outline?: [number, number][]; held?: { minute_ns: number | null; positions: OpenPosition[]; orders: OpenOrder[] } | null };
  seal?: Seal;
  /** Why the daemon's last resume or seal of this ended run was refused (paper/serve.py recovery_failures). */
  recovery?: { code: string; message: string };
  /** Whether the run's source declares Paper recovery (PAPER_RECOVERY = 1 with on_save and on_load): its runner's
   *  verdict on the journal's `started` line (engine/paper_session.py declares_recovery), while it is not sealed; null
   *  before that line or when it has none. Without it an interruption ends the run, or holds it while a position is
   *  open (engine/paper.py, HELD_FLAT). */
  recovery_declared?: boolean | null;
  /** When the run was first held (crosscheck/run_journal.py held_since, wall ns), and the positions held since then with no
   *  working stop (paper/journal.py unprotected); derived from the journal while it is not sealed. */
  held_since?: number | null;
  unprotected?: { position_id: string; instrument_id: string | null; since_ns: number | null }[];
  /** The running run's latest in-run comparison with its replay after a UTC day boundary (paper/serve.py
   *  paper.parity, Gate B): `reason` says why it diverged, failed or waits. A working copy, never sealed. */
  parity?: { state: "none" | "waiting" | "comparing" | "agrees" | "diverged" | "failed"; boundary?: string;
             until?: string | null; reason?: string | null; failures?: number };
};
/** The ledger's paper memory (paper/runs.py memory_state): why not even the smallest run fits and what frees room,
 *  as the server's admission says it, or null when one does. */
export type PaperMemory = { full: string | null; free?: number };
export type Listing = {
  runs: PaperRun[]; running: number; memory: PaperMemory | null; starting: string[];
  /** The starts on remote machines this computer is preparing or sending. */
  sending?: { machine: string; candidate: string; op_id: string }[];
  /** What prepared start the daemon takes, on which runtime image it runs, and its version. */
  start?: { format: string; runtime: string | null; version: string };
};

export type OpenOrder = {
  client_order_id: string; instrument_id: string; side: string; type: string; quantity: string;
  price: string; trigger_price: string; reduce_only: boolean;
};
export type OpenPosition = {
  position_id: string; instrument_id: string; signed_qty: string; avg_px_open: string; mark: string | null;
  unrealized_pnl: string | null; realized_pnl: string;
};
/** state.json: the account at the last minute, with its open positions and working orders. */
export type PaperState = {
  minute_ns: number; balance_total: string | null; balance_free: string | null; unrealized_pnl: string | null;
  positions: OpenPosition[]; orders: OpenOrder[];
};

/** A run's identity on the page, whichever computer it is on (lib/place.ts). */
export const runKey = (run: PaperRun) => placed(run.machine, run.paper_id);
/** A run named in words: run 7, run 7 on box. */
export const runName = (run: PaperRun) => `run ${run.paper_id}${run.machine ? ` on ${run.machine}` : ""}`;
/** Where the run `key`'s requests go: this computer's daemon, or its machine's over SSH. */
const runPath = (key: string) => { const { machine, id } = placeOf(key); return `${machine ? `/api/exec/remote/${machine}/paper` : "/api/paper"}/runs/${id}`; };

const SIGN_IN = "Sign in again; Paper runs continue on the server";
/** One JSON request to this computer's paper daemon; throws its refusal as an ApiError. */
export const paperApi = <T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> =>
  serviceApi<T>("PAPER", `/api/paper${path}`, init, SIGN_IN);
/** The same of the run `key`, to the daemon that has it. */
export const runApi = <T>(key: string, path: string, init: { method?: string; body?: unknown } = {}): Promise<T> =>
  serviceApi<T>("PAPER", `${runPath(key)}${path}`, init, SIGN_IN);
/** A machine's requests that this computer's daemon serves: a start is prepared here, a comparison replayed here. */
export const viaHere = (machine: Place | undefined) => machine ? `/remote/${machine}` : "";
/** The run `key`'s comparison with its replay, always made on this computer. */
export const comparePath = (key: string) => { const { machine, id } = placeOf(key); return `${viaHere(machine)}/runs/${id}/compare`; };

/** The run's stream of `symbol` (null: the Account view), leaving out what a page holds of the journal: the lines up to
 *  the position `at` and the contract's bars (or every contract's closes) up to `barsAt`, ids of its earlier streams. */
export const streamUrl = (key: string, symbol: string | null, at = "", barsAt = "") => {
  const query = new URLSearchParams({ ...(symbol ? { symbol } : {}), ...(at ? { at } : {}), ...(barsAt ? { bars_at: barsAt } : {}) });
  return `${runPath(key)}/stream${query.size ? `?${query}` : ""}`;
};

/** What a page start of a version takes: its last research replay's contracts the current month's universe holds
 *  (or that universe whole when it replayed the pool, `pool`) and Binance trades (null when it has no replay), the replay's others (`outside` that month, `stopped` at Binance; a
 *  start is refused either), and the account every page start runs with, as the controller states it. */
export type StartDefaults = { symbols: string[] | null; pool: boolean; outside: string[]; stopped: string[]; account: { starting_balance_usdt: string; leverage: string } };
export async function startDefaults(candidate: string): Promise<StartDefaults> {
  const found = await paperApi<{ last: { symbols: string[]; pool: boolean; outside: string[]; not_trading: Record<string, string> | null } | null; account: StartDefaults["account"] }>(`/defaults?candidate=${encodeURIComponent(candidate)}`);
  return { symbols: found.last?.symbols ?? null, pool: found.last?.pool ?? false, outside: found.last?.outside ?? [], stopped: Object.keys(found.last?.not_trading ?? {}), account: found.account };
}
