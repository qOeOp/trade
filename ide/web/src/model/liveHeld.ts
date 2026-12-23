import type { LiveRunDto } from "../lib/liveTradingDto";

type Restart = NonNullable<LiveRunDto["restarts"]>[number];

/** What the control says of a held start or of its check of the stops at Binance (live/views.py held_text; Telegram sends
 *  the same words after the run's name). A control of another release may send none: a hold is still a hold. */
const said = (row: Restart) => row.text ?? "holds a position or open orders it inherited. Its control is of another "
  + "release and sends no words for what it found: check the position and its stop at Binance now.";

/** The latest held start and its latest check of the stops at Binance, when the run has not ended and still holds in that
 *  start: no later start, and the account not yet seen flat. `row` is null before the start's first check. */
function heldCheck(restarts: readonly Restart[]): { start: Restart; row: Restart | null } | null {
  const rows = [...restarts].reverse();  // latest first
  const at = rows.findIndex((row) => row.event === "resuming" || row.event === "venue_flat_while_held");
  const latest = rows[at];
  if (latest?.event !== "resuming" || latest.held !== true) return null;
  return { start: latest, row: rows.slice(0, at).find((row) => row.event === "held_covered" || row.event === "held_uncovered") ?? null };
}

/** The notice while a run that has not ended holds in its latest start: the start's words, then its latest check's. */
export function heldNotice(restarts: readonly Restart[]): string | null {
  const held = heldCheck(restarts);
  return held && `This run ${said(held.row ?? held.start)}`;
}

/** A position at Binance that the check found short of stops, with the sizes it compared (never a balance). */
export type HeldGap = { symbol: string; side: string; position: string; stops: string };

/** A held run whose latest check did not pass, which the run's status word and colour say apart from a hold whose
 *  stops are all in place. `fail`: something is exposed now and only the user can change it (a position without its
 *  stop, an inherited entry order Binance still holds, an answer that could not be read), the hue of a position's
 *  "No protective stop" and of an unresolved run. `misses`: the run is cancelling inherited entry orders itself.
 *  `gaps` are the contracts and sides short of stops, which the pages mark on that contract; `note` says in a few
 *  words what is not about one contract (entry orders, an unreadable answer); `body` is the control's sentence. */
export type HeldAlert = { word: string; tone: "fail" | "misses"; body: string; gaps: readonly HeldGap[]; note: string | null };

/** The gap on `symbol`'s `long` or short side, if the latest check found one. */
export const heldGap = (alert: HeldAlert | null | undefined, symbol: string, long: boolean): HeldGap | null =>
  alert?.gaps.find((g) => g.symbol.toUpperCase() === symbol.toUpperCase() && g.side.toUpperCase() === (long ? "LONG" : "SHORT")) ?? null;

/** A position's line when the check found it short of stops: the sizes compared at Binance. */
export const heldGapLine = (g: HeldGap) => `No stop at Binance · position ${g.position}, stops ${g.stops}`;

/** The gap as one short phrase: BTCUSDT LONG 0.002 · stops 0. */
export const heldGapText = (g: HeldGap) => `${g.symbol} ${g.side} ${g.position} · stops ${g.stops}`;

export function heldAlert(restarts: readonly Restart[]): HeldAlert | null {
  const verdict = heldCheck(restarts)?.row;
  if (verdict?.event !== "held_uncovered") return null;
  const body = said(verdict), n = verdict.entries ?? 0;
  const gaps = verdict.unreadable ? [] : (verdict.uncovered ?? []).map((p) => ({ symbol: p.symbol ?? "?", side: p.side ?? "?", position: p.position ?? "?", stops: p.stops ?? "?" }));
  // An unreadable answer names nothing short, and a row that names nothing short is one this page cannot read either.
  if (!gaps.length && !n) return { word: "Holding, unverified", tone: "fail", body, gaps, note: "Binance's answer could not be read" };
  const note = n ? (verdict.entries_kept ? `${n} inherited entry order(s) not cancelled` : `cancelling ${n} inherited entry order(s)`) : null;
  const alert = (word: string, tone: "fail" | "misses") => ({ word, tone, body, gaps, note });
  if (gaps.length) return alert("Holding, no stop", "fail");
  return verdict.entries_kept ? alert("Holding, entry not cancelled", "fail") : alert("Holding, cancelling entries", "misses");
}
