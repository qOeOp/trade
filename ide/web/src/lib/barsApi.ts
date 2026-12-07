// A contract's bars from the page's own servers: its daily LAST bars (`market bars --timeframe 1d`) under /api/bars,
// whole UTC days at a market day (ide/research_graph/serve.py), as candles, the product's refusal coming back as its
// { code, message }; and its one-minute klines over a window from the Market page's data service (ide/overview,
// `GET /api/overview/minutes`, read from Binance's public klines when asked), as bar lines of the paper journal's
// shape so the paper candle chart draws them: a live run records no bars of its own.
import type { Candle } from "./bars";
import type { JournalLine } from "./paperApi";
import { getJson, type Unread } from "./transport";

type Bars = { bars: { columns: string[]; rows: (string | number)[][] } };

/** `symbol`'s daily bars from UTC day `start` to `end` (left out) at market day `at`: the candles; the product's
 *  refusal; or why there are none. */
export async function fetchBars(symbol: string, start: string, end: string, at: string): Promise<{ kind: "bars"; candles: Candle[] } | Unread> {
  const read = await getJson<Bars>(`/api/bars?${new URLSearchParams({ symbol, timeframe: "1d", start, end, at })}`);
  if (read.kind !== "ready" || !read.body.bars) return read.kind === "ready" ? { kind: "absent", message: "no bars" } : read;
  const bars = read.body.bars, c = Object.fromEntries(bars.columns.map((name, i) => [name, i])) as Record<string, number>, n = (v: string | number | undefined) => Number(v);
  return { kind: "bars", candles: bars.rows.map((r) => ({ time: n(r[c.ts_open_ms!]) / 1000, open: n(r[c.open!]), high: n(r[c.high!]), low: n(r[c.low!]), close: n(r[c.close!]), volume: n(r[c.volume!]) })) };
}

export type FetchedMinutes = { kind: "bars"; bars: JournalLine[] } | { kind: "absent"; message: string };

const MINUTE_NS = 60e9;

/** `symbol`'s minutes opening from `from` up to `to` (ms), each stamped at its close as a paper bar is. */
export async function fetchMinutes(symbol: string, from: number, to: number): Promise<FetchedMinutes> {
  const read = await getJson<{ minutes?: number[][] }>(`/api/overview/minutes?${new URLSearchParams({ symbol, from: String(from), to: String(to) })}`);
  if (read.kind !== "ready" || !read.body.minutes) return { kind: "absent", message: read.kind === "ready" ? "no minutes" : read.message };
  return { kind: "bars", bars: read.body.minutes.map(([open, o, h, l, c, v]) => {
    const close = open! * 1e6 + MINUTE_NS;
    return { kind: "bar", wall_ns: close, ts_event: close, open: o, high: h, low: l, close: c, volume: v };
  }) };
}
