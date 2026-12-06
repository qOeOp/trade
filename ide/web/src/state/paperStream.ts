// The journal of the run the Runs page shows, as it grows: one stream from the daemon for the run and
// the contract its chart shows (every line but other contracts' bars), with state.json, the readings
// and the exceptions its strategy raised. The page's links: the time the chart should show and the
// event to highlight, the Trades window's tab, and the day picked in the calendar.
import { streamUrl, type JournalLine, type Readings, type PaperState, type RuntimeFailure, type Seal } from "../lib/paperApi";
import { CATEGORIES, type Category } from "../model/paper";
import { atom, persistedAtom, useAtom } from "./atom";

export type Stream = {
  paperId: number; symbol: string | null; lines: JournalLine[]; bars: JournalLine[];
  /** Every contract's bar closes ([bar time ns, close]), by symbol: the Account view's stream only. */
  closes: Record<string, [number, number][]>;
  state: PaperState | null; readings: Readings | null; seal: Seal | null; failures: RuntimeFailure[];
  /** The stream itself: asking for its first batch (a run opened, or another contract of it), sending, or
   *  lost and reconnecting. */
  link: "connecting" | "open" | "lost";
  /** Whether the run's first batch of lines has arrived, all its parts: before it nothing is known of the run, after it
   *  what the stream has not sent (readings of a run that has written none) is missing, not being read. */
  loaded: boolean;
  /** Whether this stream has sent its own first batch, all its parts: `loaded`, the lines and the readings carry over
   *  from another contract's stream of the run, while this contract's bars come only with that batch. */
  answered: boolean;
};
const stream = atom<Stream | null>(null);
export const useStream = () => useAtom(stream);

/** What the charts move to (ms): a moment (`from` = `to`, an event picked) or a span picked in a table (a
 *  trade, a cycle, a compared order group), which they also mark (`mark`). The Events list highlights this line. */
export const chartFocus = atom<{ from: number; to: number; mark: boolean; n: number } | null>(null);
export const highlighted = atom<JournalLine | null>(null);
/** The trade (its id) the Trades and Cycles lists highlight: one picked on the equity chart or in the list. */
export const pickedTrade = atom<string | null>(null);
export const usePickedTrade = () => useAtom(pickedTrade);
/** A UTC day (YYYY-MM-DD) the chart and the events are limited to, or null. */
export const pickedDay = atom<string | null>(null);
/** The tab the Trades window shows; a click on a chart marker turns it to the events. */
export const tradesTab = atom<"trades" | "orders" | "events" | "logs" | "exceptions" | "compare">("trades");
/** Whether the equity chart draws its buy and hold over a backtest and over a paper run, kept for the viewer. */
export const holdShown = persistedAtom<{ backtest: boolean; paper: boolean }>("rg-equity-hold@1", { backtest: true, paper: false },
  (v): v is { backtest: boolean; paper: boolean } => typeof (v as { backtest?: unknown })?.backtest === "boolean" && typeof (v as { paper?: unknown }).paper === "boolean");
/** Whether the equity chart draws a backtest's equal-weight basket, kept for the viewer. */
export const basketShown = persistedAtom<boolean>("rg-equity-basket@1", true, (v): v is boolean => typeof v === "boolean");
/** The month (YYYY-MM) the calendar shows, or null for the run's latest. */
export const calendarMonth = atom<string | null>(null);
/** The event categories the Events list shows. */
export const shownCategories = atom<ReadonlySet<Category>>(new Set(CATEGORIES));

let n = 0;
export const showTime = (ms: number) => chartFocus.set({ from: ms, to: ms, mark: false, n: ++n });
const showSpan = (from: number, to: number) => chartFocus.set({ from: Math.min(from, to), to: Math.max(from, to), mark: true, n: ++n });
/** A closed trade or cycle picked in its table: highlighted there and shown and marked on the chart. */
export const pickTrade = (id: string, from: number, to: number) => { pickedTrade.set(id); showSpan(from, to); };

let source: EventSource | null = null;
type Closes = Stream["closes"];
// What the page holds of the run shown beyond its lines: each contract's bars and every contract's closes,
// as their streams last had them. They show at once when the chart switches back, and the stream then
// sends only what came since (a resumed stream).
let cached: { paperId: number | null; bars: Map<string, JournalLine[]>; closes: Closes } = { paperId: null, bars: new Map(), closes: {} };

/** `whole`, a stream's first batch (all of it again), as `had` where it brings nothing more, else `had`
 *  and what follows it: an unchanged journal keeps its identity, so what reads it is not worked out
 *  again. Lines are append-only; `had` is used only while `whole` still holds its last line in place. */
function again(had: JournalLine[], whole: JournalLine[]): JournalLine[] {
  const n = had.length, same = (a?: JournalLine, b?: JournalLine) => !!a && !!b && a.kind === b.kind && a.wall_ns === b.wall_ns && a.ts_event === b.ts_event;
  if (!n || whole.length < n || !same(whole[n - 1], had[n - 1])) return whole;
  return whole.length === n ? had : [...had, ...whole.slice(n)];
}

// A resumed stream's first batch after what the page held when it asked (a reconnect may ask again with
// what it held then, so what came since is dropped first): the lines after the first `n`; the bars after
// `upTo` (ns, a double's precision either side); each contract's closes after its last.
const linesAfter = (had: JournalLine[], n: number, more: JournalLine[]) => (had.length === n && !more.length ? had : [...had.slice(0, n), ...more]);
function barsAfter(had: JournalLine[], upTo: number, more: JournalLine[]): JournalLine[] {
  const kept = had.length && Number(had.at(-1)!.ts_event) > upTo ? had.filter((b) => Number(b.ts_event) <= upTo) : had;
  const last = kept.length ? Number(kept.at(-1)!.ts_event) : -Infinity, fresh = more.filter((b) => Number(b.ts_event) > last);
  return fresh.length ? [...kept, ...fresh] : kept;
}
const closesAfter = (had: Closes, more: Closes): Closes => ({ ...had, ...Object.fromEntries(Object.entries(more).map(([k, found]) => {
  const last = had[k]?.at(-1)?.[0] ?? -Infinity;
  return [k, [...(had[k] ?? []), ...found.filter(([t]) => t > last)]];
})) });

/** Follows `paperId` with the bars of `symbol` (null: none), replacing the previous stream. */
export function follow(paperId: number | null, symbol: string | null): void {
  const now = stream.get();
  if (now && now.paperId === paperId && now.symbol === symbol && source) return;
  source?.close();
  source = null;
  if (paperId === null) { stream.set(null); return; }
  // Lines of the same run carry over while another contract's stream starts, and its bars or the closes as
  // they last were; the stream is asked for what came since.
  const kept = now?.paperId === paperId ? now : null;
  if (cached.paperId !== paperId) cached = { paperId, bars: new Map(), closes: {} };
  const lines = kept?.lines ?? [], bars = (symbol && cached.bars.get(symbol)) || [], held = symbol ? {} : cached.closes;
  const lasts = Object.values(held).map((c) => c.at(-1)?.[0] ?? 0);
  const upTo = symbol ? (bars.length ? Number(bars.at(-1)!.ts_event) : 0) : lasts.length ? Math.min(...lasts) : 0;
  stream.set({ paperId, symbol, lines, bars, closes: held, state: kept?.state ?? null,
               readings: kept?.readings ?? null, seal: kept?.seal ?? null, failures: kept?.failures ?? [], link: "connecting",
               loaded: kept?.loaded ?? false, answered: false });
  const events = new EventSource(streamUrl(paperId, symbol, lines.length ? { lines: lines.length, last: lines.at(-1)!.wall_ns, bars: upTo } : null));
  source = events;
  let first = true, firstCloses = true, from: { lines: number; bars: number } | null = null;
  // An unannounced first batch (the whole journal again: a sealed run, or another journal than the page's) for a page
  // that holds the run: its parts are kept here and replace what the page holds once all are here, so what is shown
  // never shrinks to a first part meanwhile (#4659). A page holding nothing shows each part as it comes (#4609).
  let pending: { lines: JournalLine[]; bars: JournalLine[]; closes: Closes } | null = null;
  const update = (f: (s: Stream) => Stream) => { const s = stream.get(); if (s && source === events) stream.set(f(s)); };
  events.addEventListener("resumed", (event) => { from = JSON.parse((event as MessageEvent).data); });
  events.addEventListener("lines", (event) => {
    const lines = JSON.parse((event as MessageEvent).data) as JournalLine[];
    const bars = lines.filter((l) => l.kind === "bar"), rest = lines.filter((l) => l.kind !== "bar");
    const held = first && !from ? stream.get() : null;
    if (held && (held.lines.length || held.bars.length || Object.keys(held.closes).length)) pending = { lines: [], bars: [], closes: {} };
    if (pending) {
      pending.lines = pending.lines.concat(rest);
      pending.bars = pending.bars.concat(bars);
      first = false;
      update((s) => (s.link === "open" ? s : { ...s, link: "open" }));
      return;
    }
    // The first batch is what came since, when resumed; else the whole journal again, which replaces what
    // an earlier stream of the run gave. A later batch that adds nothing to either keeps it as it was, so what
    // is derived from it once per list (trades) is not derived again.
    update((s) => {
      const next = { ...s, link: "open" as const,
        lines: !first ? (rest.length ? [...s.lines, ...rest] : s.lines) : from ? linesAfter(s.lines, from.lines, rest) : again(s.lines, rest),
        bars: !first ? (bars.length ? [...s.bars, ...bars] : s.bars) : from ? barsAfter(s.bars, from.bars, bars) : again(s.bars, bars) };
      if (symbol) cached.bars.set(symbol, next.bars);
      return next;
    });
    first = false;
  });
  events.addEventListener("closes", (event) => {
    const found = JSON.parse((event as MessageEvent).data) as Closes;
    if (pending) {
      for (const [k, pairs] of Object.entries(found)) pending.closes[k] = (pending.closes[k] ?? []).concat(pairs);
      firstCloses = false;
      return;
    }
    // Like the lines, the first batch is every close so far, or those since when resumed.
    update((s) => {
      const closes = firstCloses && !from ? found : closesAfter(s.closes, found);
      if (!symbol) cached.closes = closes;
      return { ...s, closes };
    });
    firstCloses = false;
  });
  // A first batch may come in parts (paper/serve.py first()): the run is loaded once all of them are here.
  events.addEventListener("loaded", () => {
    const whole = pending;
    pending = null;
    update((s) => {
      if (!whole) return { ...s, loaded: true, answered: true };
      const next = { ...s, link: "open" as const, lines: again(s.lines, whole.lines), bars: again(s.bars, whole.bars),
                     closes: symbol ? s.closes : whole.closes, loaded: true, answered: true };
      if (symbol) cached.bars.set(symbol, next.bars);
      else cached.closes = next.closes;
      return next;
    });
  });
  events.addEventListener("state", (event) => update((s) => ({ ...s, state: JSON.parse((event as MessageEvent).data) })));
  events.addEventListener("failures", (event) => update((s) => ({ ...s, failures: JSON.parse((event as MessageEvent).data) })));
  // A stream's readings carry the equity path from `equity_from` on (paper/serve.py equity_tail): the rest is kept.
  events.addEventListener("readings", (event) => update((s) => {
    const { equity_from, ...sent } = JSON.parse((event as MessageEvent).data) as Readings & { equity_from: number };
    return { ...s, readings: { ...sent, equity: [...(s.readings?.equity ?? []).slice(0, equity_from), ...sent.equity] } };
  }));
  events.addEventListener("end", (event) => {
    update((s) => ({ ...s, seal: JSON.parse((event as MessageEvent).data) }));
    events.close();
  });
  // A reconnected stream starts again: resumed from what the page held when it first asked, or whole.
  events.onopen = () => { first = firstCloses = true; from = null; pending = null; };
  events.onerror = () => update((s) => ({ ...s, link: "lost" }));
}
