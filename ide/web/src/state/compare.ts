// A sealed run's comparison with its replay (python -m cli.main paper compare, run by the paper
// daemon): the latest one of the run the Runs page shows, read when the run is picked and every few
// seconds while one is running.
import { ApiError } from "../lib/transport";
import { comparePath, paperApi } from "../lib/paperApi";
import { polled, type Poll } from "../lib/polled";
import { atom, useAtom } from "./atom";

const POLL_MS = 3000;

/** An order pair's first difference: its stage and class (crosscheck/comparison.py _row). */
export type Stage = "decision" | "fill" | "fee" | "funding";
export type RowClass = "same" | "time" | "type" | "quantity" | "price" | "amount" | "run_only" | "replay_only";
/** What a source received besides klines (crosscheck/fed.py VALUES). */
export type Fed = "metrics" | "premium_index" | "index_price";
type FedCounts<K extends Fed = Fed> = Record<`${"missing" | "late" | "differing"}_${K}`, number>;
export type Cause = "settlement" | "missing_bar" | "late_bar" | "late_aggregate" | "bar_mismatch" | Fed | "warmup" | "contract_terms" | "window_end" | "entry_gate" | "held" | "unbooked_funding" | "unexplained" | "consequence";
type Fill = { ts: string; ts_ns: number; qty: string; px: string; commission: string };
type OrderSide = { order: string; type: string; init: string; init_ns: number; qty: string; price: string | null; trigger: string | null; status: string; fill: Fill | null };
export type OrderRow = {
  role: string; side: "BUY" | "SELL"; stage: Stage | null; class: RowClass; run: OrderSide | null; replay: OrderSide | null;
  decision_delay_ms?: number; delay_ms?: number; price_bps?: number;
  /** One side alone had it rejected or denied, and neither filled. */
  refused_alone?: boolean;
};
/** An entry order with its position's exits on either side (crosscheck/comparison.py compare_group); `first` is the
 *  order row of its first difference (null for funding). */
export type Group = {
  instrument: string; side: "BUY" | "SELL"; at: string; at_ns: number; orders: OrderRow[];
  funding: { run: string | null; replay: string | null };
  class: "same" | "differs" | "run_only" | "replay_only"; stage: Stage | null; first: number | null;
  cause?: Cause; look_ahead_suspect?: boolean; follows?: string;
  /** Its orders can come of other prices paid, or of another decision: to be read by hand. */
  by_hand?: boolean;
  evidence?: { missing_bars: number; late_bars: number; late_aggregate_bars: number; unknown_bars: number; side_down_bars: number; side_down_reasons: SideDown[];
               published_late_bars: number;
               publication_delay_ms: string | null; early_bars: number; early_lead_ms: string | null; differing_bars: number;
               first: string | null; warmup: boolean; terms: string[];
               unbooked_funding: string | null } & FedCounts;
};
/** The group counts are null when the replay wrote no order events. */
type Summary = {
  run_orders: number; run_fills: number; replay_orders: number | null; replay_fills: number | null; groups: number | null;
  same: number | null; differs: number | null; run_only: number | null; replay_only: number | null; consequences: number | null;
  look_ahead_suspects: number | null; missing_bars: number; late_bars: number; late_aggregate_bars: number; unknown_bars: number;
  side_down_bars: number;
  published_late_bars: number;
  early_bars: number; differing_bars: number;
  warmup_differs: number; terms_differ: number; equity_max_difference: string | null;
  /** The equity minutes that differ for no known cause: a divergence, as an unexplained group or a look-ahead suspect. */
  equity_unexplained_minutes: number;
} & FedCounts;
/** An equity minute that differs (crosscheck/equity.py equity_differences), with what the comparison knows of it. */
export type EquityDifference = { minute: string; minute_ns: number; run: string; replay: string; difference: string;
  cause: "orders_differ" | "fill_timing" | "paused" | "mark_rounding" | "stale_marks" | "unexplained"; orders: string[] };
/** A contract's bars: complete counts, and the first of each kind listed. */
/** Why the side connection that reads Binance's send times was down (engine/kline_events.py): "starting" before a
 *  process's first connection. */
export type SideDown = "starting" | "closed" | "silent" | "refused" | "error";
type ContractBars = { archive: number; live: number; missing_bars: number; late_bars: number; late_aggregate_bars: number;
                      unknown_bars: number; side_down_bars: number;
                      published_late_bars: number; early_bars: number; differing_bars: number; missing: string[]; late: string[];
                      late_aggregate: { bar_type: string; bucket_end: string; late_ms: string }[];
                      unknown: string[]; side_down: { close: string; reason: SideDown }[]; published_late: { close: string; delay_ms: string }[]; early: { close: string; lead_ms: string }[]; live_only: string[];
                      differing: { close: string; fields: Record<string, [string, string]> }[] };
/** A contract's metrics, or closes of an index, in a Paper or Live comparison: complete counts, and the first of each kind listed. */
type ContractFed<K extends Fed> = { archive: number; live: number; missing: string[]; late: string[]; live_only: string[];
  differing: { at: string; fields: Record<string, [string | null, string | null]> }[] } & FedCounts<K> & Record<`live_only_${K}`, number>;
/** comparison.json (crosscheck.comparison.FORMAT); `groups` is null when the replay wrote no order events. */
type Result = {
  kind: "paper" | "live"; paper_id?: number; window: { start: string; end: string }; market_day: string; image_ref: string;
  /** "rest": a preliminary comparison, the minutes after `preliminary.market_day` read from Binance's public REST. */
  data_source?: "archive" | "rest"; preliminary?: { market_day: string | null; until: string } | null;
  replay: { status: "passed" | "invalid"; problems: { code?: string; message?: string }[] };
  summary: Summary; groups: Group[] | null;
  inputs: Record<string, { bars: ContractBars; metrics: ContractFed<"metrics"> | null; premium_index: ContractFed<"premium_index"> | null; index_price: ContractFed<"index_price"> | null; warmup: { same: boolean } | null;
                           terms: { differs: string[]; fees: string[] } | null }>;
  /** `differences`: the first of the minutes that differ, those with no known cause before the others; the summary counts the unexplained ones in full. */
  equity: { run: [number, string][]; replay: [number, string][]; differences: EquityDifference[] };
};
export type Comparison = {
  /** The run compared (lib/paperApi.ts runKey). */
  key: string; state: "none" | "comparing" | "failed" | "done";
  /** `next_actions`: what the refusal says to do next. */
  error?: { code: string; message: string; next_actions?: string[] }; result?: Result;
};

const comparison = atom<Comparison | null>(null);
export const useComparison = () => useAtom(comparison);

let followed: string | null = null, poll: Poll | null = null;
const failed = (key: string, error: unknown): Comparison => ({ key, state: "failed",
  error: error instanceof ApiError ? { code: error.code, message: error.message, next_actions: error.next }
    : { code: "PAPER_FAILED", message: String(error) } });

/** Follows the latest comparison of the run `key` (null, or a run not sealed yet: none). */
export function followComparison(key: string | null): void {
  if (followed === key) return;
  followed = key;
  poll?.stop();
  comparison.set(null);
  poll = key === null ? null : polled(() => paperApi<Omit<Comparison, "key">>(comparePath(key)).then((found): Comparison => ({ ...found, key }), (error) => failed(key, error)),
    (found) => found.state === "comparing" ? POLL_MS : null, comparison.set);
}

/** Replays a sealed run on the archive and compares it (`preliminary`: on Binance's REST where the archive does not
 *  reach yet); the result is read back as it lands. */
export async function compare(key: string, preliminary = false): Promise<void> {
  comparison.set({ key, state: "comparing" });
  try {
    await paperApi(comparePath(key), { method: "POST", body: preliminary ? { preliminary: true } : {} });
  } catch (error) {
    if (followed === key) comparison.set(failed(key, error));
    return;
  }
  if (followed === key) await poll?.read();
}
