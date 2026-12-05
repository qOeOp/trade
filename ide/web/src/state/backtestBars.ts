// A contract's daily bars over the shown backtest's window (model/backtest.ts) at the market day it read,
// read once per contract, days and market day for the session: the backtest's candles on the contract chart,
// and every contract's closes for the equity chart's buy and hold. Where they are not to be had, what the
// chart says instead; a read that failed is asked again each time its chart is shown again. Each read is a product
// process on the page's server, sharing its memory with every other read the page asks for, so at most AT_ONCE run at
// a time: a pool's hundreds of contracts wait here, not ahead of the page's other reads on the server.
import { useEffect, useMemo } from "react";
import type { Candle } from "../lib/bars";
import { fetchBars } from "../lib/barsApi";
import { DAY_MS } from "../lib/time";
import type { Backtest } from "../model/backtest";
import { atom, useAtom } from "./atom";

/** Being read; read; refused by the product (its code and words); or not to be had, with why. */
export type LoadedBars = { kind: "reading" } | { kind: "ready"; candles: Candle[] } | { kind: "refused"; code: string; message: string } | { kind: "absent"; message: string };
const loaded = atom<ReadonlyMap<string, LoadedBars>>(new Map());
const put = (key: string, value: LoadedBars) => loaded.set(new Map(loaded.get()).set(key, value));
const day = (ms: number) => new Date(ms).toISOString().slice(0, 10);

/** The UTC days the window covers: from its first day to the day after its last (ms, the end left out). */
export const daysOf = (window: readonly [number, number]): [string, string] =>
  [day(Math.floor(window[0] / DAY_MS) * DAY_MS), day(Math.ceil(window[1] / DAY_MS) * DAY_MS)];

const AT_ONCE = 2;
let running = 0;
/** The reads asked for and not yet sent, by key, in the order asked; and how many charts shown want each key. */
const waiting = new Map<string, () => Promise<void>>(), wanted = new Map<string, number>();

function send(): void {
  for (const [key, go] of waiting) {
    if (running >= AT_ONCE) return;
    waiting.delete(key);
    running += 1;
    void go().finally(() => { running -= 1; send(); });
  }
}

/** Reads `symbol`'s daily bars from UTC day `start` to `end` at `market` under `key`, unless they are read or being read. */
function read(key: string, symbol: string, start: string, end: string, market: string): void {
  wanted.set(key, (wanted.get(key) ?? 0) + 1);
  const last = loaded.get().get(key)?.kind;
  if (last === "reading" || last === "ready") return;
  put(key, { kind: "reading" });
  waiting.set(key, () => fetchBars(symbol, start, end, market).then((r) => put(key, r.kind === "bars" ? { kind: "ready", candles: r.candles } : r)));
  send();
}

/** A chart no longer shows `keys`: the reads of those no chart wants and not yet sent are forgotten, and asked anew
 *  when one is shown again. */
function drop(keys: readonly string[]): void {
  for (const key of keys) wanted.set(key, (wanted.get(key) ?? 1) - 1);
  const left = keys.filter((key) => !wanted.get(key) && waiting.delete(key));
  if (!left.length) return;
  const next = new Map(loaded.get());
  for (const key of left) next.delete(key);
  loaded.set(next);
}

/** The buy and hold of `symbols` over `b`'s window at `market`: their daily closes ([day start s, close]) by symbol,
 *  null until every one is read and when any is not to be had (a buy and hold short of a contract would mislead);
 *  and why there is none: no market day, the first contract's refusal, or which contracts have no daily bar (null
 *  while any is being read, and when each has one). */
export function useBuyAndHold(symbols: readonly string[], b: Backtest | null, market: string | null): { closes: Record<string, [number, number][]> | null; note: string | null } {
  const all = useAtom(loaded), [start, end] = b ? daysOf(b.window) : ["", ""], asked = symbols.join();
  const keys = useMemo(() => (b && market ? symbols.map((s) => [s, `${s}:${start}:${end}@${market}`] as const) : []), [asked, start, end, market, b !== null]);
  useEffect(() => {
    for (const [s, key] of keys) read(key, s, start, end, market!);
    return () => drop(keys.map(([, key]) => key));
  }, [keys]);
  // Anew only as one of them is read: a key's bars, once read, stay as they are.
  const found = keys.map(([s, key]) => [s, all.get(key)] as const), kinds = found.map(([, l]) => l?.kind).join();
  const closes = useMemo(() => {
    if (!found.length || found.some(([, l]) => l?.kind !== "ready" || !l.candles.length)) return null;
    return Object.fromEntries(found.map(([s, l]) => [s, (l as { candles: Candle[] }).candles.map((c) => [c.time, c.close] as [number, number])]));
  }, [keys, kinds]);
  if (!b || !symbols.length) return { closes, note: null };
  if (!market) return { closes, note: "The report names no market day." };
  if (found.some(([, l]) => !l || l.kind === "reading")) return { closes, note: null };
  const failed = found.find(([, l]) => l!.kind !== "ready")?.[1];
  if (failed) return { closes, note: barsNote(failed) };
  const none = found.filter(([, l]) => l!.kind === "ready" && !l!.candles.length).map(([s]) => s);
  return { closes, note: none.length ? `No daily bars of ${none.join(", ")} from ${start} to ${end} in this deployment's market.` : null };
}

/** `symbol`'s daily bars over `b`'s window at `market`; null when there is no backtest, contract or market day. */
export function useBacktestBars(symbol: string, b: Backtest | null, market: string | null): LoadedBars | null {
  const all = useAtom(loaded), [start, end] = b ? daysOf(b.window) : ["", ""];
  const key = symbol && b && market ? `${symbol}:${start}:${end}@${market}` : null;
  useEffect(() => {
    if (!key) return;
    read(key, symbol, start, end, market!);
    return () => drop([key]);
  }, [key]);
  if (!b || !symbol) return null;
  return key ? all.get(key) ?? { kind: "reading" } : { kind: "absent", message: "the line names no market day" };
}

/** What the contract chart says of the backtest's bars it does not draw: being read, refused, why they are not to be had. */
export function barsNote(l: LoadedBars | null): string | null {
  if (!l || l.kind === "ready") return null;
  if (l.kind === "reading") return "Reading daily bars…";
  if (l.kind === "absent") return `Backtest bars · ${l.message}`;
  return `Backtest bars · ${l.code}: ${l.message}`;
}
