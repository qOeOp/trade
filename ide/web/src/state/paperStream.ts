// The journal of the run the Runs page shows, as it grows: one stream from the daemon for the run and
// the contract its chart shows (every line but other contracts' bars), with state.json, the readings
// and the exceptions its strategy raised. The page's links: the time the chart should show and the
// event to highlight, the Trades window's tab, and the day picked in the calendar.
import { streamUrl, type Readings, type PaperState, type Seal } from "../lib/paperApi";
import type { JournalLine, RuntimeFailure } from "../lib/journal";
import { signedOut } from "../lib/transport";
import { CATEGORIES, type Category } from "../model/paper";
import { atom, persistedAtom, useAtom } from "./atom";

export type Stream = {
  /** The run followed (lib/paperApi.ts runKey). */
  key: string; symbol: string | null; lines: JournalLine[]; bars: JournalLine[];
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
type View = { at: string; bars: JournalLine[]; closes: Stream["closes"] };
// What the page holds of a run, by the journal positions its streams named (an event's id, paper/journal.py Cursor): the
// lines up to `at`, and of each contract shown (null: the Account view) its bars, or every contract's closes, up to that
// view's own `at`. They show at once when the chart switches back; a stream is asked for what follows them.
type Held = { key: string | null; at: string; lines: JournalLine[]; views: Map<string | null, View> };
const nothing = (key: string | null): Held => ({ key, at: "", lines: [], views: new Map() });
const unseen: View = { at: "", bars: [], closes: {} };
let held = nothing(null);
const RETRY_MS = 3_000;  // a browser's own delay before it reconnects

/** Follows `key` with the bars of `symbol` (null: none), replacing the previous stream. */
export function follow(key: string | null, symbol: string | null): void {
  const now = stream.get();
  if (now && now.key === key && now.symbol === symbol && source) return;
  source?.close();
  source = null;
  if (key === null) { stream.set(null); return; }
  // Another contract of the same run: what the page last read of the run stays while its stream starts.
  const kept = now?.key === key ? now : null;
  if (held.key !== key) held = nothing(key);
  const { bars, closes } = held.views.get(symbol) ?? unseen;
  stream.set({ key, symbol, lines: kept?.lines ?? held.lines, bars, closes, state: kept?.state ?? null,
               readings: kept?.readings ?? null, seal: kept?.seal ?? null, failures: kept?.failures ?? [], link: "connecting",
               loaded: kept?.loaded ?? false, answered: false });
  open(key, symbol);
}

function open(key: string, symbol: string | null): void {
  const events = new EventSource(streamUrl(key, symbol, held.at, held.views.get(symbol)?.at));
  source = events;
  const update = (f: (s: Stream) => Stream) => { const s = stream.get(); if (s && source === events) stream.set(f(s)); };
  // The daemon says first whether the stream goes on from what the page holds. When it does not (another journal under the
  // run's ID, or a daemon of another release, which knows no positions), the journal follows whole.
  let begun = false, resumed = false, reached = "";
  events.addEventListener("resumed", (event) => { resumed = JSON.parse((event as MessageEvent).data); begun = false; });
  // What a stream sends is held once an event names a position it has not named before: a stream cut before that is asked
  // again from the last one, and starts from what is held up to there.
  const take = (event: Event, add: (s: Stream) => Partial<Stream>) => update((s) => {
    if (!begun && !resumed) held = nothing(key);
    const { bars, closes } = held.views.get(symbol) ?? unseen;
    const from = begun ? s : { ...s, lines: held.lines, bars, closes, loaded: resumed && s.loaded }, next = { ...from, link: "open" as const, ...add(from) };
    begun = true;
    const { lastEventId } = event as MessageEvent;
    if (lastEventId !== reached) {
      reached = held.at = lastEventId;
      held.lines = next.lines;
      held.views.set(symbol, { at: reached, bars: next.bars, closes: next.closes });
    }
    return next;
  });
  // A batch that adds nothing to the lines or the bars keeps them as they were, so what is derived from them once per list
  // (trades) is not again. A page holding nothing shows a first batch's parts as they come (#4609).
  events.addEventListener("lines", (event) => take(event, (s) => {
    const lines = JSON.parse((event as MessageEvent).data) as JournalLine[];
    const bars = lines.filter((l) => l.kind === "bar"), rest = lines.filter((l) => l.kind !== "bar");
    return { lines: rest.length ? [...s.lines, ...rest] : s.lines, bars: bars.length ? [...s.bars, ...bars] : s.bars };
  }));
  events.addEventListener("closes", (event) => take(event, (s) => {
    const found = Object.entries(JSON.parse((event as MessageEvent).data) as Stream["closes"]);
    return { closes: { ...s.closes, ...Object.fromEntries(found.map(([k, pairs]) => [k, [...(s.closes[k] ?? []), ...pairs]])) } };
  }));
  events.addEventListener("loaded", () => update((s) => ({ ...s, loaded: true, answered: true })));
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
  // A lost stream is opened again here for as long as the run is followed, since its URL names what the page holds by now.
  // So is one refused, which the browser would leave closed: the page's server answers 502 while the daemon restarts.
  events.onerror = () => {
    update((s) => ({ ...s, link: "lost" }));
    events.close();
    setTimeout(() => { if (source === events && !signedOut()) open(key, symbol); }, RETRY_MS);
  };
}
