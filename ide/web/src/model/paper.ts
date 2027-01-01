import { dateTime, type TimeZone } from "../lib/time";
// What a paper run's journal means on the page: each line's category and description, the fills as
// chart markers, the positions as spans, the working orders as price lines and the days as returns.
import { brief, clockSpan, plural, amount, fixed, net, places } from "../lib/format";
import type { OpenOrder, OpenPosition } from "../lib/paperApi";
import { symbolOf, type JournalLine, type Precision } from "../lib/journal";

export const CATEGORIES = ["system", "data", "order", "position", "account", "strategy", "lifecycle"] as const;
export type Category = (typeof CATEGORIES)[number];
export const CATEGORY_LABEL: Record<Category, string> = {
  system: "System", data: "Data", order: "Orders", position: "Positions", account: "Account", strategy: "Strategy", lifecycle: "Lifecycle",
};
// Every kind a Paper run journals is here or named as not an event (tests/paper/test_journal_kinds_on_page.py).
const KIND: Record<string, Category> = {
  started: "system", waiting: "system", resumed: "system", socket: "system", kline_socket: "system",
  stop_requested: "system", stopping: "system", summary_written: "system", reports_failed: "system", restart: "system",
  data_gap: "data", bar_repeated: "data", late_aggregate: "data", kline_missing: "data", metrics_unsubscribed: "data", premium_index_unsubscribed: "data", index_price_unsubscribed: "data",
  order: "order", release_late: "order", position: "position", funding_settlement: "account",
  protection_gap: "strategy", refusal: "strategy", entry_not_sent: "strategy",
  instrument_status: "lifecycle", delisted: "lifecycle", settlement: "lifecycle", membership: "lifecycle", membership_stale: "lifecycle", delisting_scheduled: "lifecycle",
  contracts_unread: "data", contracts_read: "data",
};
/** A funding settlement no position was held at: the journal keeps one per contract and funding hour. */
export const flatSettlement = (line: JournalLine) =>
  line.kind === "funding_settlement" && Array.isArray(line.positions) && !line.positions.length;
/** A line's category in the Events list; bars, metrics, index closes, warm-up digests, minute snapshots and flat settlements are
 *  not events. */
export const categoryOf = (line: JournalLine): Category | null => (flatSettlement(line) ? null : KIND[line.kind] ?? null);
/** A line's contract: its instrument, else the symbol or bar type it names; "" for a run-wide line. */
export const contractOf = (line: JournalLine) => symbolOf(line.instrument_id ?? line.symbol ?? line.bar_type);

const MS = 1e6;
/** When the event happened, in ms: the venue's stamp where it has one, else the runner's clock. */
export const eventMs = (line: JournalLine) => Number(line.ts_event ?? line.settlement_ns ?? line.wall_ns) / MS;

const dayNames = new Map<number, string>();
/** A UTC day as 2026-10-25, each day's name made once (a run's minutes ask for the same few). */
export const utcDay = (ms: number) => {
  const day = Math.floor(ms / 86_400_000);
  let name = dayNames.get(day);
  if (name === undefined) dayNames.set(day, (name = new Date(day * 86_400_000).toISOString().slice(0, 10)));
  return name;
};
/** When a run waiting for its warm-up starts on its data (ms): the last `waiting` line's time, else null. */
export function warmupAt(lines: readonly JournalLine[]): number | null {
  for (let i = lines.length - 1; i >= 0; i--) if (lines[i]!.kind === "waiting") return Number(lines[i]!.until_ns) / MS;
  return null;
}

export const last = (value: unknown) => String(value ?? "").split(".").pop() ?? "";  // OrderSide.BUY → BUY
/** BUY → Buy, LONG → Long, STOP_MARKET → stop market. */
export const word = (value: unknown) => { const w = last(value).toLowerCase().replace(/_/g, " "); return w.charAt(0).toUpperCase() + w.slice(1); };
const NONE: Precision = { price: -1, size: -1 };

// Who or what asked a run to stop, in words.
const BY: Record<string, string> = { STOP_FILE: "by you", DURATION: "at its set duration", SIGTERM: "by a Docker or host restart", KILLED: "by a Docker or host restart", SIGINT: "by an interrupt", HELD_FLAT: "once its held positions closed" };
const by = (reason: unknown) => BY[String(reason)] ?? `by ${word(reason).toLowerCase()}`;

/** A bar type as its period: BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL → 5-minute bar. */
const bar = (type: unknown) => {
  const t = String(type ?? ""), m = /-(\d+)-([A-Z]+)-/.exec(t);
  return m ? `${m[1]}-${m[2]!.toLowerCase()} bar` : `Bar ${t}`;
};

/** One line in words, without its time, contract or category; prices and sizes in the contract's decimals. */
export function describe(line: JournalLine, digits: ReadonlyMap<string, Precision> = new Map(), zone: TimeZone = "UTC"): string {
  const f = line, d = digits.get(symbolOf(line.instrument_id)) ?? NONE;
  const qtyPx = (qty: unknown, px: unknown) => `${fixed(qty, d.size) ?? ""}${px != null && px !== "None" ? ` @ ${fixed(px, d.price)}` : ""}`;
  switch (line.kind) {
    case "order": {
      const what = String(f.type ?? "").replace(/^Order/, "");
      if (what === "Filled") return `Filled ${word(f.order_side)} ${qtyPx(f.last_qty, f.last_px)} · ${word(f.order_type).toLowerCase()}`;
      if (what === "Initialized") return `New ${word(f.order_side)} ${word(f.order_type).toLowerCase()} ${qtyPx(f.quantity, f.price ?? f.trigger_price)}${f.reduce_only ? " · reduce only" : ""}`;
      if (what === "Rejected" || what === "Denied") return String(f.reason ?? what);
      return what;
    }
    case "position": {
      const what = String(f.type ?? "").replace(/^Position/, "");
      if (what === "Closed") return `Closed · realized ${fixed(f.realized_pnl, 2) ?? ""} USDT`;
      return `${what} ${word(f.side).toLowerCase()} ${fixed(Math.abs(amount(f.signed_qty) ?? 0), d.size)}${f.avg_px_open ? ` · avg ${fixed(f.avg_px_open, d.price)}` : ""}`;
    }
    case "data_gap": return `${f.missing_bars} one-minute bars missing`;
    case "bar_repeated": return `${bar(f.bar_type)} sent again, not passed to the strategy`;
    case "late_aggregate": return `${bar(f.bar_type)} came late`;
    case "kline_missing": return `${bar(f.bar_type)} closing at ${dateTime((Number(f.missing_ns) + MS) / MS, zone)} had not come: no entries until it or the next one does`;
    case "metrics_unsubscribed": return "Metrics no longer followed";
    case "premium_index_unsubscribed": return "Premium index no longer followed";
    case "index_price_unsubscribed": return "Index price no longer followed";
    case "release_late": return `Fill of ${f.client_order_id} reached the cache after its bar's callbacks ran`;
    case "entry_not_sent": return `${f.client_order_id ? `Entry ${f.client_order_id}` : "Close"} not sent: ${f.code === "PAPER_NOT_A_MEMBER" ? "not in the universe now" : String(f.reason ?? f.code)}`;
    case "membership": return `${f.member ? "In" : "Out of"} the ${f.month} universe`;
    case "membership_stale": return `The ${f.month} universe is not there yet`;
    case "delisting_scheduled": return f.scheduled_ms == null ? "Binance withdrew its delisting: back in the universe" : "Binance scheduled its delisting: out of the universe";
    case "contracts_unread": return "Binance's contract list could not be read: a delisting would not be seen";
    case "contracts_read": return "Binance's contract list is read again";
    case "resumed": return "Resumed from its checkpoint";
    case "reports_failed": return `Native reports not written: ${f.error}`;
    case "kline_socket": return f.state === "up" ? "Binance send-time stream connected" : `Binance send-time stream ${f.reason === "error" ? "failed" : String(f.reason ?? "down")}`;
    case "socket": return `${String(f.endpoint ?? "").replace(/^binance-futures-/, "Binance ").replace(/-/g, " ")} ${word(f.state).toLowerCase()}`;
    case "funding_settlement": return `Funding settled at ${f.stream_rate}, mark ${f.mark ?? "unknown"}`;
    case "protection_gap": return `Position ${f.position} exceeds its stop orders (${f.stop_quantity})`;
    case "refusal": return `Refused: ${f.code}`;
    case "started": return `Started on ${plural((f.symbols as string[] | undefined)?.length ?? 0, "contract")}`;
    case "waiting": return `Waiting for the input start, ${dateTime(Number(f.until_ns) / MS, zone)}`;
    case "stop_requested": return `Stop requested ${by(f.reason)}, ${plural(Number(f.open_orders ?? 0), "working order")}`;
    case "stopping": return `Stopping, ${f.open_orders} working orders left`;
    case "summary_written": return "Summary written";
    case "instrument_status": return String(f.status ?? "").slice(0, 120);
    case "delisted": return `Binance delisted the contract, ${dateTime(Number(f.termination_ns) / MS, zone)}`;
    case "settlement": return f.price == null ? `Not settled: ${f.reason}` : `Settled at ${f.price}, inferred from Binance's trades after the delisting${Array.isArray(f.filled_at) ? `; filled at ${f.filled_at.join(", ")}` : ""}`;
    case "restart": {
      const on = Array.isArray(f.symbols) ? ` · ${plural(f.symbols.length, "contract")}` : "";
      return `${f.again ?? `Started again after ${brief(clockSpan(Number(f.from_ns) / MS, Number(f.to_ns) / MS))}`}${on}`;
    }
    default: return line.kind;
  }
}

/** A stretch a chain was paused or offline, from the earlier run's stop to the next one's start (ms), with
 *  what happened at the stop and how the next run took over (ending.ts); "idle" when no run ran between the
 *  end of one chain and the start of the next (model/stretches.ts). */
export type Restart = { from: number; to: number; gap: "paused" | "offline" | "idle"; lead: string; resumed: string };
/** The restarts a joined journal holds (model/chain.ts). */
export const restartsOf = (lines: readonly JournalLine[]): Restart[] =>
  lines.filter((l) => l.kind === "restart").map((l) => ({ from: Number(l.from_ns) / MS, to: Number(l.to_ns) / MS,
    gap: l.gap === "paused" || l.gap === "idle" ? l.gap : "offline", lead: String(l.lead ?? ""), resumed: String(l.resumed ?? "restarted") }));

export type Exit = "stop" | "target" | "other";
/** `opening` is null where fills are not netted into positions (Live: its native fills are shown as they are). */
export type Fill = { ms: number; symbol: string; buy: boolean; px: number; qty: number; opening: boolean | null; exit: Exit | null; line: JournalLine };

/** How an order of `orderType` (STOP_MARKET) closes a position: a stop, a target (a limit or take-profit), else other. */
export const exitOf = (orderType: string): Exit =>
  orderType.includes("STOP") ? "stop" : /LIMIT|TAKE_PROFIT/.test(orderType) ? "target" : "other";
/** A working order's kind and the price it works at: a stop at its trigger, a reduce-only order a target, else an entry. */
export function orderKind(o: OpenOrder): { kind: Exit | "entry"; price: number | null } {
  const stop = last(o.type).includes("STOP");
  return { kind: stop ? "stop" : o.reduce_only ? "target" : "entry", price: amount(stop ? o.trigger_price : o.price) ?? amount(o.price) };
}

/** The fills in journal order, each opening (adding to the position) or closing with how it closed; a
 *  restart holds nothing (the account died with the run before it). */
export function fills(lines: readonly JournalLine[]): Fill[] {
  const held = new Map<string, number>(), digits = new Map<string, number>();
  const found: Fill[] = [];
  for (const line of lines) {
    if (line.kind === "restart") held.clear();
    if (line.kind !== "order" || line.type !== "OrderFilled") continue;
    const symbol = symbolOf(line.instrument_id), buy = last(line.order_side) === "BUY";
    digits.set(symbol, Math.max(digits.get(symbol) ?? 0, places(line.last_qty)));
    const qty = amount(line.last_qty) ?? 0, before = held.get(symbol) ?? 0, after = net(before + (buy ? qty : -qty), digits.get(symbol)!);
    held.set(symbol, after);
    const opening = Math.abs(after) > Math.abs(before) && Math.sign(after) !== -Math.sign(before);
    found.push({ ms: eventMs(line), symbol, buy, px: amount(line.last_px) ?? 0, qty, opening,
                 exit: opening ? null : exitOf(last(line.order_type)), line });
  }
  return found;
}

/** Where a contract held a position, from its fills: [start, end (null while open), long]; one still open
 *  at a restart ends where the run before it stopped. */
export function spans(found: readonly Fill[], symbol: string, restarts: readonly Restart[] = []): [number, number | null, boolean][] {
  const out: [number, number | null, boolean][] = [];
  let held = 0, r = 0, digits = 0;
  const upTo = (ms: number) => {
    for (; r < restarts.length && restarts[r]!.from <= ms; r++) if (held !== 0) { held = 0; const open = out[out.length - 1]; if (open) open[1] = restarts[r]!.from; }
  };
  for (const fill of found) {
    if (fill.symbol !== symbol) continue;
    upTo(fill.ms);
    const before = held;
    digits = Math.max(digits, places(fill.line.last_qty));
    held = net(held + (fill.buy ? fill.qty : -fill.qty), digits);
    if (before === 0 && held !== 0) out.push([fill.ms, null, held > 0]);
    else if (before !== 0 && held === 0) { const open = out[out.length - 1]; if (open) open[1] = fill.ms; }
    else if (Math.sign(before) !== Math.sign(held)) {
      const open = out[out.length - 1]; if (open) open[1] = fill.ms;
      out.push([fill.ms, null, held > 0]);
    }
  }
  upTo(Infinity);
  return out;
}

export type PriceLine = { id: string; price: number; kind: Exit | "entry"; label: string; side: string; quantity: string };
/** A contract's working orders as price lines: stops, targets (reduce-only limits) and limit entries. */
export function priceLines(orders: readonly OpenOrder[], symbol: string): PriceLine[] {
  return orders.filter((o) => symbolOf(o.instrument_id) === symbol).flatMap((o) => {
    const { kind, price } = orderKind(o);
    if (price == null) return [];
    return [{ id: o.client_order_id, price, kind, label: kind === "entry" ? "Entry" : kind === "stop" ? "SL" : "TP", side: last(o.side), quantity: o.quantity }];
  });
}

/** `warn`: a short word in the failure hue beside the position on its chart (Live: no stop at Binance). */
export type Held = { long: boolean; quantity: number; average: number; pnl: number | null; warn?: string };
/** The contract's open position at the last minute, if it holds one. */
export function heldOf(positions: readonly OpenPosition[], symbol: string): Held | null {
  const p = positions.find((x) => symbolOf(x.instrument_id) === symbol), qty = amount(p?.signed_qty), average = amount(p?.avg_px_open);
  return p && qty && average != null ? { long: qty > 0, quantity: Math.abs(qty), average, pnl: amount(p.unrealized_pnl) } : null;
}

type Day = { day: string; ret: number; fills: number };
/** Each UTC day's return from the equity path (the last equity of the day over the day before's), with its fills. */
export function days(equity: readonly [number, number][], starting: number, found: readonly Fill[]): Day[] {
  const closes = new Map<string, number>();
  for (const [ns, value] of equity) closes.set(utcDay(ns / MS), value);
  const counts = new Map<string, number>();
  for (const f of found) counts.set(utcDay(f.ms), (counts.get(utcDay(f.ms)) ?? 0) + 1);
  let previous = starting;
  return [...closes].sort(([a], [b]) => a.localeCompare(b)).map(([day, close]) => {
    const ret = close / previous - 1;
    previous = close;
    return { day, ret, fills: counts.get(day) ?? 0 };
  });
}
