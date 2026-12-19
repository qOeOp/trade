// The paper daemon (python -m cli.main paper serve) under /api/paper, reached through the page's own
// server. Its refusals are { code, message }, as the product's are. A POST carries the token the page's
// server put in the page, without which that server refuses it.
import { MISSING } from "./format";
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
/** One distinct exception the strategy raised (engine/run.py runtime-failure): where, what, how often
 *  and its first traceback. `instrument_id` is "unconstructed" before a strategy exists, "various" for
 *  the record that counts the ones past the first hundred. */
export type RuntimeFailure = {
  stage: string; exception_type: string; instrument_id: string; code: string | null; message: string;
  traceback: string; count: number;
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
  /** When the run was first held (paper/compare.py held_since, wall ns), and the positions held since then with no
   *  working stop (paper/serve.py unprotected); derived from the journal while it is not sealed. */
  held_since?: number | null;
  unprotected?: { position_id: string; instrument_id: string | null; since_ns: number | null }[];
  /** The running run's latest in-run comparison with its replay after a UTC day boundary (paper/serve.py
   *  paper.parity, Gate B): `reason` says why it diverged, failed or waits. A working copy, never sealed. */
  parity?: { state: "none" | "waiting" | "comparing" | "agrees" | "diverged" | "failed"; boundary?: string;
             until?: string | null; reason?: string | null; failures?: number };
};
/** The ledger's paper memory (paper/runs.py memory_state): why not even the smallest run fits and what frees room,
 *  as the server's admission says it, or null when one does. */
export type PaperMemory = { full: string | null };
export type Listing = { runs: PaperRun[]; running: number; memory: PaperMemory; starting: string[] };

/** One journal line (engine/paper.py): its kind, wall clock and the kind's own fields. */
export type JournalLine = { kind: string; wall_ns: number; [field: string]: unknown };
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

/** One JSON request to the paper daemon; throws its refusal as an ApiError. */
export const paperApi = <T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> =>
  serviceApi<T>("PAPER", `/api/paper${path}`, init, "Sign in again; Paper runs continue on the server");

/** What a page holds of a run's journal, for its stream to leave out: its first `lines` lines but bars,
 *  the last written at `last` (wall ns), and the bars (or every contract's closes) up to `bars` (ns). */
type Resume = { lines: number; last: number; bars: number };

export const streamUrl = (paperId: number, symbol: string | null, resume: Resume | null = null) => {
  const query = new URLSearchParams({ ...(symbol ? { symbol } : {}), ...(resume ? { lines: `${resume.lines}`, last: `${resume.last}`, bars: `${resume.bars}` } : {}) });
  return `/api/paper/runs/${paperId}/stream${query.size ? `?${query}` : ""}`;
};

/** A Nautilus money or quantity text ("99990.12 USDT", "0.010") as a number. */
export const amount = (value: unknown): number | null => {
  if (value == null) return null;
  const n = Number(String(value).split(" ")[0]);
  return Number.isFinite(n) ? n : null;
};

/** BTCUSDT-PERP.BINANCE → BTCUSDT. */
export const symbolOf = (instrument: unknown) => String(instrument ?? "").split("-")[0] ?? "";
/** A contract's base asset: BTCUSDT → BTC, 1000PEPEUSDT → PEPE, SHIB1000USDT → SHIB. */
export const baseAsset = (symbol: string) =>
  symbolOf(symbol).replace(/(USDT|USDC|USD)$/, "").replace(/^(1000000|10000|1000|1M)(?=[A-Z])|(?<=[A-Z])(1000000|10000|1000|1M)$/, "") || symbol;

/** The decimals a journal number prints ("51200.3" → 1; -1 when it is not one): a quantity's is its contract's size precision. */
export const places = (v: unknown): number => {
  const m = /^-?\d+(?:\.(\d+))?$/.exec(String(v ?? "").split(" ")[0] ?? "");
  return m ? m[1]?.length ?? 0 : -1;
};
/** A float64 sum of quantities brought back to the `digits` decimals they print: 51200.3 − 30100.1 − 21100.2
 *  is 0, not 3.6e-12, so a closed position reads as flat. */
export const net = (sum: number, digits: number): number => Number(sum.toFixed(Math.max(digits, 0)));
/** A contract's price and size decimals, -1 where the journal has not shown one yet. */
export type Precision = { price: number; size: number };
/** Each contract's decimals as the journal prints them: bars and accepted orders carry the instrument's
 *  precision (average prices are floats and say nothing; a denied or rejected order may carry any). */
export function precisions(lines: readonly JournalLine[]): Map<string, Precision> {
  const out = new Map<string, Precision>();
  const failed = new Set(lines.filter((l) => l.type === "OrderDenied" || l.type === "OrderRejected").map((l) => l.client_order_id));
  for (const l of lines) {
    if ((l.kind !== "bar" && l.kind !== "order") || (l.kind === "order" && failed.has(l.client_order_id))) continue;
    const symbol = symbolOf(l.instrument_id), p = out.get(symbol) ?? { price: -1, size: -1 };
    for (const key of l.kind === "bar" ? ["close"] : ["price", "trigger_price", "last_px"]) p.price = Math.max(p.price, places(l[key]));
    if (l.kind === "order") p.size = Math.max(p.size, places(l.quantity), places(l.last_qty));
    out.set(symbol, p);
  }
  return out;
}
/** A number with thousands separators and `digits` decimals (unknown: as few as it needs, up to 8). */
export const fixed = (value: unknown, digits = -1): string | null => {
  const n = amount(value);
  if (n == null) return null;
  let f = numbers.get(digits);
  if (!f) numbers.set(digits, (f = new Intl.NumberFormat("en-US", digits < 0 ? { maximumFractionDigits: 8 } : { minimumFractionDigits: digits, maximumFractionDigits: digits })));
  return f.format(n);
};
/** An amount with its sign, a true minus and none on what rounds to zero; a missing one as MISSING. */
export const signed = (n: number | null, digits = 2) => {
  if (n == null) return MISSING;
  const r = digits < 0 ? n : +n.toFixed(digits) || 0;
  return `${r > 0 ? "+" : r < 0 ? "−" : ""}${fixed(Math.abs(r), digits)}`;
};
const numbers = new Map<number, Intl.NumberFormat>();  // one formatter a number of decimals, kept
