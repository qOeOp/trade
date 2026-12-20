// What the page reads from a run's journal, Paper's or Live's: its lines, the strategy's exceptions, the
// instruments its lines name and the decimals they print.
import { places } from "./format";

/** One journal line (engine/paper.py): its kind, wall clock and the kind's own fields. */
export type JournalLine = { kind: string; wall_ns: number; [field: string]: unknown };
/** One distinct exception the strategy raised (engine/run.py runtime-failure): where, what, how often
 *  and its first traceback. `instrument_id` is "unconstructed" before a strategy exists, "various" for
 *  the record that counts the ones past the first hundred. */
export type RuntimeFailure = {
  stage: string; exception_type: string; instrument_id: string; code: string | null; message: string;
  traceback: string; count: number;
};
/** BTCUSDT-PERP.BINANCE → BTCUSDT. */
export const symbolOf = (instrument: unknown) => String(instrument ?? "").split("-")[0] ?? "";
/** A contract's base asset: BTCUSDT → BTC, 1000PEPEUSDT → PEPE, SHIB1000USDT → SHIB. */
export const baseAsset = (symbol: string) =>
  symbolOf(symbol).replace(/(USDT|USDC|USD)$/, "").replace(/^(1000000|10000|1000|1M)(?=[A-Z])|(?<=[A-Z])(1000000|10000|1000|1M)$/, "") || symbol;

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
