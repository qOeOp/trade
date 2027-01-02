// What a run stands at now: what it holds with the stop protecting it, and its working orders. Live's rows are its native events as they are (live/views.py keeps the last of them, and the older ones an order or position
// that has not ended still needs): a position's latest event, an order's latest event while it has not ended. Paper's come from the listing (paper/serve.py held()).
import { placeOf } from "../lib/place";
import type { LiveEventRow } from "../lib/liveTradingDto";
import { amount, fixed } from "../lib/format";
import type { Listing, PaperRun } from "../lib/paperApi";
import { symbolOf } from "../lib/journal";
import { heldGap } from "./liveHeld";
import type { LiveRun } from "./liveTrading";

/** A held position; `stops` are the triggers of the working orders protecting it, nearest the mark first (none, or not known: empty). */
export type Held = { key: string; symbol: string; long: boolean; qty: number; entry: number | null; mark: number | null; pnl: number | null; stops: number[] };
export type Working = { key: string; symbol: string; buy: boolean | null; qty: number | null; type: string; trigger: number | null; price: number | null; reduceOnly: boolean;
  /** Whether it still works is not known (liveWorking): shown, and never counted as protecting a position. */
  unknown?: true };
type LiveStatus = { word: string; tone: "meets" | "misses" | "fail" | "masked" };

const ms = (ns: string | number | null | undefined) => (ns == null || ns === "" ? NaN : Number(ns) / 1e6);
const at = (row: LiveEventRow) => ms(row.ts_event ?? row.observed_ns);
const num = (v: string | null | undefined) => (v == null ? null : amount(v));

/** The latest row of each key, in the rows' own time order; `merged`, each field from the latest row that carries it. */
function latest(rows: readonly LiveEventRow[], key: (row: LiveEventRow) => string | null | undefined, merged = false): LiveEventRow[] {
  const found = new Map<string, LiveEventRow>();
  for (const row of [...rows].sort((a, b) => (at(a) || 0) - (at(b) || 0))) {
    const k = key(row);
    if (k) found.set(k, merged ? { ...found.get(k), ...row } : row);
  }
  return [...found.values()];
}

/** Whether the run may hold something, so a list the control could not read (null) is not an empty one: not one that
 *  ended or was never started, nor one without the account slot, which is given up only on proof that nothing is held. */
const mayHold = (run: LiveRun) => !run.ended && run.hostState !== "prepared" && run.accountOwned !== false;
/** What the run holds, or its orders, is not known: never shown as none. */
export const heldUnknown = (run: LiveRun) => run.positions == null && mayHold(run);
export const ordersUnknown = (run: LiveRun) => run.orders == null && mayHold(run);
/** A journal being written: it grew while it was read, or the runner is up and has not written its first event (it reads
 *  the account first). Not known yet, not damaged. */
export const unwritten = (run: LiveRun) => native(run) === "changed" || run.running && native(run) === "missing";
/** The run's events could not be read, an ended run's included, so its fills and equity are not known either; a run that
 *  never armed has none. */
export const eventsUnread = (run: LiveRun) => run.orders == null && !["prepared", "not_armed", "preflight_complete", "preflight_failed"].includes(run.hostState ?? "");
const native = (run: LiveRun) => run.evidence?.find((e) => e.source === "native")?.state;

/** The positions whose latest native event leaves them open: none once the run ended, since every ended state is flat
 *  at Binance and a run ended by `venue_flat` may lack the close in its records (live/README.md). */
export function liveHeld(run: LiveRun): Held[] {
  if (run.ended) return [];
  return latest(run.positions ?? [], (r) => r.position_id).flatMap((r) => {
    const signed = num(r.signed_qty) ?? 0;
    if (r.event_type === "PositionClosed" || r.side === "FLAT" || signed === 0) return [];
    return [{ key: r.position_id!, symbol: symbolOf(r.instrument_id), long: signed > 0, qty: Math.abs(signed), entry: num(r.avg_px_open), mark: null, pnl: null, stops: [] }];
  });
}

/** The leg of `symbol` a Live run's pages show, the capsule and the chart's level alike (#3949): of a contract held both
 *  ways (Hedge), the one the latest check found without its stop when there is one, so No stop names it; else the first. */
export function shownLeg(run: LiveRun, symbol: string): { held: Held; bare: boolean } | null {
  const legs = liveHeld(run).filter((h) => h.symbol === symbol), bare = legs.find((h) => heldGap(run.heldAlert, symbol, h.long));
  const held = bare ?? legs[0];
  return held ? { held, bare: !!bare } : null;
}

/** Positions marked at the run's own venue's mark price (`marks`, live/prices.py) where they have no mark of their own:
 *  the mark and the unrealised P&L it gives. An estimate for a glance; the account of record is Binance. */
function marked(held: readonly Held[], marks: Readonly<Record<string, number>> | undefined): Held[] {
  return held.map((h) => {
    const mark = h.mark ?? marks?.[h.symbol] ?? null;
    return { ...h, mark, pnl: h.pnl ?? (mark === null || h.entry === null ? null : (mark - h.entry) * h.qty * (h.long ? 1 : -1)) };
  });
}

/** Whether a working order protects a held position: a trigger on the other side of its contract. */
const protects = (o: Working, held: readonly Held[]) => !o.unknown && o.trigger !== null && held.some((h) => h.symbol === o.symbol && o.buy === !h.long);
/** The triggers of every working order protecting a held position, nearest its mark (else its entry) first. */
const stopsFor = (h: Held, working: readonly Working[]) => {
  const from = h.mark ?? h.entry ?? 0;
  return working.filter((o) => protects(o, [h])).map((o) => o.trigger!).sort((a, b) => Math.abs(a - from) - Math.abs(b - from));
};

/** Whether an order still works, as the control says (`open`, live/views.py); undefined when it is not known. A control of
 *  another release may not say: then only an event that ends any order, or fills of all of it (`filled`, of the rows it
 *  sent), tells it has ended, and one filled in part may still work. */
function works(r: LiveEventRow, filled: number): boolean | undefined {
  if (r.open != null) return r.open;
  if (filled && filled >= (num(r.quantity) ?? 0) - 1e-9) return false;
  return r.event_type === "OrderFilled" ? undefined : !["OrderCanceled", "OrderRejected", "OrderExpired", "OrderDenied"].includes(r.event_type);
}

/** The orders that have not ended, or may not have, each with the quantity its fills left. Every other fact comes from
 *  the order's latest event that carries it: Nautilus's OrderSubmitted and OrderAccepted carry only ids and times, and
 *  OrderUpdated the amended quantity, price and trigger (live/views.py leaves a key out when the native event has none).
 *  None once the run ended: as its positions, its orders are gone at Binance, though a cancelled stop may still read accepted. */
function liveWorking(run: LiveRun): Working[] {
  if (run.ended) return [];
  const filled = new Map<string, number>();
  for (const r of run.orders ?? []) if (r.event_type === "OrderFilled" && r.client_order_id)
    filled.set(r.client_order_id, (filled.get(r.client_order_id) ?? 0) + (num(r.last_qty) ?? 0));
  return latest(run.orders ?? [], (r) => r.client_order_id, true).flatMap((r) => {
    const open = works(r, filled.get(r.client_order_id!) ?? 0);
    return open === false ? [] : [{
      key: r.client_order_id!, symbol: symbolOf(r.instrument_id), buy: r.order_side == null ? null : r.order_side === "BUY",
      qty: num(r.left ?? r.quantity), trigger: num(r.trigger_price), price: num(r.price),
      type: (r.order_type ?? "order").toLowerCase().replace(/_/g, " ") + (open ? "" : " (may have filled)"),
      reduceOnly: false, ...open ? {} : { unknown: true as const },
    }];
  });
}

/** A Live run now: what it holds (marked at its venue's mark price, each with its stop), its working orders split into
 *  the stops protecting a position and the entries. */
export type LiveSnapshot = { held: Held[]; stops: Working[]; entries: Working[];
  /** The positions, or the orders, could not be read: the lists are empty and mean nothing. */
  heldUnknown: boolean; ordersUnknown: boolean; unwritten: boolean;
  /** The latest start holds around what it inherited (LiveRun.heldNotice): it only watches, and a stop closes nothing.
   *  Nor does one of an `interrupted` run: it only keeps the run from starting again (live/runs.py _interrupted). */
  holds: boolean; interrupted: boolean };
export function liveSnapshot(run: LiveRun): LiveSnapshot {
  const working = liveWorking(run), open = liveHeld(run), stops = working.filter((o) => protects(o, open));
  const held = marked(open, run.marks).map((h) => ({ ...h, stops: stopsFor(h, stops) }));
  return { held, stops, entries: working.filter((o) => !stops.includes(o)), heldUnknown: heldUnknown(run), ordersUnknown: ordersUnknown(run),
    unwritten: unwritten(run), holds: run.heldNotice != null, interrupted: run.hostState === "interrupted" };
}

/** The run's state as one coloured word, as the run picker says it. */
export function liveStatus(run: LiveRun): LiveStatus {
  const state = run.hostState, stopping = run.stopRequested === true;
  if (state === "unresolved") return { word: "Unresolved", tone: "fail" };
  if (run.running) return stopping ? { word: "Stopping", tone: "misses" }
    : run.heldAlert ? { word: run.heldAlert.word, tone: run.heldAlert.tone }
    : run.heldNotice ? { word: "Holding", tone: "misses" } : { word: "Running", tone: "meets" };
  if (run.ended) return { word: "Ended", tone: "masked" };
  return { word: state ? state.replace(/_/g, " ") : "Unknown", tone: "misses" };
}

/** A Live run left unresolved, in words: "Live run rsi@1 is unresolved and left BTCUSDT long 0.002 open", or that what
 *  it left open is not known. */
export const unresolvedLine = (run: LiveRun) => {
  const held = liveHeld(run), { machine } = placeOf(run.id);
  return `${run.environment === "demo" ? "Demo" : "Live"} run ${run.candidate}${machine ? ` on ${machine}` : ""} is unresolved${held.length ? ` and left ${held.map((h) => `${h.symbol} ${h.long ? "long" : "short"} ${fixed(h.qty)}`).join(", ")} open` : heldUnknown(run) ? "; what it left open is unknown" : ""}`;
};

/** The Runs button's dot, on the stripe: red while a Live run is unresolved or holds a
 *  position it cannot show a stop for, or the paper daemon does not answer; green while a Live or paper run runs. */
export const runsDot = (live: readonly LiveRun[], paper: Listing | null, service: string): "fail" | "meets" | undefined =>
  service === "offline" || live.some((r) => r.hostState === "unresolved" || r.heldAlert?.tone === "fail") ? "fail"
    : live.some((r) => r.running) || (paper?.running ?? 0) > 0 ? "meets" : undefined;

/** Whether a paper run that is not sealed has no state to read its positions from; one that has sent no order, as
 *  before its first snapshot, holds nothing. */
export const paperUnknown = (run: PaperRun) => run.state !== "sealed" && !run.readings?.held && run.readings?.orders_submitted !== 0;

/** A paper run's open positions as the runner's last state has them. */
export function paperHeld(run: PaperRun): Held[] {
  return (run.readings?.held?.positions ?? []).flatMap((p) => {
    const signed = amount(p.signed_qty) ?? 0;
    return signed === 0 ? [] : [{ key: p.position_id, symbol: symbolOf(p.instrument_id), long: signed > 0, qty: Math.abs(signed),
                                  entry: amount(p.avg_px_open), mark: amount(p.mark), pnl: amount(p.unrealized_pnl), stops: [] }];
  });
}
