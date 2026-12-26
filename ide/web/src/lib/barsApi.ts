// A contract's bars from the page's own servers: its daily LAST bars (`market bars --timeframe 1d`) under /api/bars,
// whole UTC days at a market day (ide/research_graph/serve.py), as candles, the product's refusal coming back as its
// { code, message }; and a Live run's contract's one-minute klines over a window from Live control (live/prices.py,
// `GET /api/live/minutes/…`, read from the public klines of the run's own venue when asked), as bar lines of the paper
// journal's shape so the paper candle chart draws them: a live run records no bars of its own.
import type { Candle } from "./bars";
import type { JournalLine } from "./journal";
import { liveApiAt } from "./liveTradingApi";
import type { Place } from "./place";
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

/** `symbol`'s minutes in `environment`, read by the Live control at `place`, opening from `from` up to `to` (ms), each stamped at its close as a paper bar is. */
export async function fetchMinutes(place: Place, environment: "live" | "demo", symbol: string, from: number, to: number): Promise<FetchedMinutes> {
  let minutes: number[][];
  try { minutes = (await liveApiAt(place)<{ minutes: number[][] }>(`/minutes/${environment}/${encodeURIComponent(symbol)}/${from}/${to}`)).minutes; }
  catch (error) { return { kind: "absent", message: error instanceof Error ? error.message : String(error) }; }
  return { kind: "bars", bars: minutes.map(([open, o, h, l, c, v]) => {
    const close = open! * 1e6 + MINUTE_NS;
    return { kind: "bar", wall_ns: close, ts_event: close, open: o, high: h, low: l, close: c, volume: v };
  }) };
}
