// The History page's heatmap (docs/plans/line-close-history-test-20261110.zh.md 4) from `research history` as it is:
// each closed or closing line's participants, the tiles' colour steps, the rows hidden or shown and their order.
// Everything shown is read from the command; nothing is derived here but order, colour and the display-only cause
// class (cause). A line's own columns and readings are model/historyLine.ts.
import type { HistoryCell, HistoryLine, HistoryRow, HistorySummary } from "../lib/historyApi";
import { rangesOf, stepOf, type Step } from "./heat";
import { verdictOf } from "./historyReading";

export type Metric = "annual_return" | "mark_max_drawdown" | "sharpe_365";
export type Order = "verdict" | "development" | "median" | "holdout_return" | "holdout_sharpe" | "holdout_drawdown";
export type Cause = "sign_flip" | "positive_outside" | "other";
/** Whether a cell is counted: not under `short_days`, and not a holdout the market's end cut before the planned
 *  holdout's end (`cut`); for a holdout this is report/history.py's _countable. */
export const counted = (cell: HistoryCell): boolean => !cell.short && !cell.cut;

/** A cell's words without measures: no contract held the declared warm-up in its window, its run is invalid, or there is none yet (a trial `line history` registered whose
 *  run is under way or was interrupted: the ledger cannot tell them apart, so neither is called running). */
export const unreadLabel = (cell: HistoryCell): string => (cell.untradable ? "No warm-up" : cell.status === "invalid" ? "Invalid" : "No run");

/** Whether a cell takes the star: report/history.py judged it, as a segment a verdict reads, passing its gate. */
export const passesGate = (cell: HistoryCell | null): boolean => cell?.passes === true;

/** `holdout_prior_trials` as the API gives it: the count of counted trials, in this ledger and those of earlier version lines,
 *  that already searched the line's holdout (its own history trials left out), or null when the API gave none (before the
 *  line's first research trial). Zero is a count: none was counted, which says nothing of searches outside them. */
export const priorTrials = (line: HistoryLine): number | null => line.holdout_prior_trials?.trials ?? null;

/** The earlier searches by line and purpose, one phrase each ("rsi-twin, history: 2 trials"; "no line" for a trial on none), then
 *  those of each earlier version line's ledger ("ledger of v0.8: 182 trials"). */
export const priorGroups = (line: HistoryLine): string[] => {
  const prior = line.holdout_prior_trials, words = (n: number) => `${n} ${n === 1 ? "trial" : "trials"}`;
  return prior ? [...prior.by_line.map((g) => `${g.line ?? "no line"}, ${g.purpose}: ${words(g.trials)}`),
    ...prior.earlier_lines.map((g) => `ledger of ${g.line}: ${words(g.trials)}`)] : [];
};

/** Whose looks the ledger was given when it was made, and the earlier lines it holds none of, one sentence each. */
export const carriedWords = (line: HistoryLine): string[] => {
  const carried = line.holdout_prior_trials?.carried_looks;
  return !carried ? [] : [...(carried.lines.length ? [`This ledger was given the looks of ${carried.lines.map((g) => g.line).join(", ")}`] : []),
    ...(carried.note ? [`Note: ${carried.note}`] : [])];
};

/** A summary's `missing` in words, in the API's order: "veto 2022" is the 2022 veto year, the others the
 *  development run's deflated Sharpe, the control run, a countable holdout, the other candidates' holdouts and its deflated Sharpe; a name this page does not know is shown as it came. */
export const missingWords = (missing: readonly string[]): string[] =>
  missing.map((m) => m.startsWith("veto ") ? `the ${m.slice(5)} veto year` : m === "control" ? "the control run"
    : m === "development deflated Sharpe" ? "the development run's deflated Sharpe" : m === "holdout" ? "a countable holdout" : m === "other holdouts" ? "the other candidates' holdouts" : m === "holdout deflated Sharpe" ? "the holdout's deflated Sharpe" : m);
/** The veto years among `missing`, as "the 2022 veto year". */
export const missingYears = (missing: readonly string[]): string[] => missingWords(missing.filter((m) => m.startsWith("veto ")));
/** "a", "a and b", "a, b and c". */
export const listed = (items: readonly string[]): string => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

/** Whether a row's veto years, or its segment `label`, were never replayed since its holdout failed its gate. */
export const vetoNotRun = (row: HistoryRow): boolean => (row.not_run ?? []).some((l) => l !== "forward" && !l.startsWith("development"));
export const notRun = (row: HistoryRow, label: string): boolean => (row.not_run ?? []).includes(label);
export const NOT_RUN = "Not run: the holdout failed its gate, so no other segment could make this candidate pass";

/** The veto verdict's hover: its rule, or, when a veto year is missing (`missing`), which years and that nothing is
 *  decided, unless a whole year read already lost money, which a missing year cannot change (#4072). */
export function vetoTip(s: HistorySummary): string {
  const years = missingYears(s.missing), uncovered = s.veto.uncovered ?? [];
  const rule = years.length && s.veto.passes === false ? `Fails: a whole veto year read lost money, which no reading of ${listed(years)} can change`
    : years.length ? `No verdict: no readings for ${listed(years)}, so the veto years are not judged`
    : s.veto.whole_years ? "Every whole veto year's annual return at least 0; equity at zero counts as -100%, drawdowns are otherwise readings only" : "No whole veto year to judge";
  return uncovered.length ? `${rule}. Not read: ${listed(uncovered)}, which this participant's data does not cover whole or long enough for its warm-up` : rule;
}

/** A cell's other history trials of its segment (`superseded`) in words, or null when it has none. They may come
 *  before the shown run (an invalid one replayed again) or after it (a rerun that never ran), so the words say neither. */
export const supersededWords = (cell: HistoryCell): string | null =>
  cell.superseded?.length ? `Other trial${cell.superseded.length === 1 ? "" : "s"} of this segment: ${listed(cell.superseded.map(String))}, kept in the ledger` : null;

/** A verdict's `judged_on` in words: "the development gate, the veto years and the holdout". */
const judgedWords = (on: string | null): string => listed((on ?? "").split(" and ").map((p) => p === "development" ? "the development gate" : p === "veto" ? "the veto years" : `the ${p}`));

/** The combined verdict's hover: what it read, or, with readings missing (`missing`), the failing part that decides
 *  it (#3895), else that it is undecided: the holdout's own pass then does not make the row pass; `skipped` when its veto years or control were not run. */
export function combinedTip(s: HistorySummary, skipped = false): string {
  if (skipped && s.passes === false) return `Fails the closing rule on ${judgedWords(s.judged_on)}; the other segments were not run once the holdout failed`;
  const lacks = missingWords(s.missing);
  if (s.passes === false) return `Fails the closing rule on ${judgedWords(s.judged_on)}${lacks.length ? `, which no reading of ${listed(lacks)} can change` : ""}`;
  if (lacks.length) return `Undecided: no reading of ${listed(lacks)}. A verdict needs every reading it is defined on, unless a part already fails`;
  return s.judged_on ? `On ${judgedWords(s.judged_on)}${s.veto.whole_years ? "" : ": no whole veto year counts"}` : "Nothing countable to judge";
}

const EDGES = [0.02, 0.15, 0.4] as const, DRAWDOWN_EDGES = [0.05, 0.15, 0.3] as const, SHARPE_EDGES = [0.25, 1, 2] as const;
const percent = (v: number) => `${Math.round(v * 100)}%`;
/** The colour step of an annual return: grey within ±2%, then ±1 to ±3 at 15% and 40%. */
export const returnStep = (value: number | null | undefined): Step | null => stepOf(value, EDGES);
export const RETURN_RANGES = rangesOf(EDGES, percent);

/** A cell's colour step by the measure shown: the annual return as returnStep; the max drawdown (a positive fraction)
 *  only on the down side, grey under 5% and deeper at 15% and 30%; the Sharpe by sign, grey within ±0.25, then 1 and 2. */
export function metricStep(metric: Metric, m: Pick<NonNullable<HistoryCell["measures"]>, "annual_return" | "mark_max_drawdown" | "sharpe_365">): Step | null {
  if (metric === "annual_return") return returnStep(m.annual_return);
  if (metric === "sharpe_365") return stepOf(m.sharpe_365, SHARPE_EDGES);
  return m.mark_max_drawdown == null ? null : stepOf(-Math.abs(m.mark_max_drawdown), DRAWDOWN_EDGES);
}

/** What the colour says for the measure shown, for the page's legend. */
export function colourWords(metric: Metric): string {
  if (metric === "annual_return") return `annual return (${RETURN_RANGES[0]} to ${RETURN_RANGES[6]})`;
  if (metric === "sharpe_365") return "Sharpe (below −2 to above +2, grey within ±0.25)";
  const [a, , c] = DRAWDOWN_EDGES.map(percent);
  return `max drawdown (grey under ${a}, deeper red to ${c} and beyond)`;
}

/** A row with no edge, hidden unless asked for (3.7, P3): the combined verdict rejects it (a missing reading included: #3895) and
 *  neither part outside the development period made money: its whole veto years' median annual return (when the test
 *  has whole years; not run since the holdout failed, the holdout alone counts) and its holdout's annual return are each at most 0. A row the verdict passes, leaves undecided or
 *  voids (no summary) is never hidden. */
export function noEdge(row: HistoryRow): boolean {
  const s = row.summary;
  if (s?.passes !== false) return false;
  const veto = s.veto.whole_years === 0 || (s.veto.median_annual_return ?? Infinity) <= 0;
  return veto && (s.holdout.annual_return ?? Infinity) <= 0;
}

/** A row's cause class, for display only, derived from its readings: `sign_flip` when the development period made money
 *  but the whole veto years' median or the holdout lost it; `positive_outside` when the holdout and the whole veto
 *  years' median (if the test has whole years) both made money, all of them run; `other` for the rest (a development period that lost,
 *  a flat or missing reading, or no summary). */
export function cause(row: HistoryRow): Cause {
  const s = row.summary;
  if (!s) return "other";
  const dev = row.development.measures?.annual_return ?? null, held = s.holdout.annual_return, years = s.veto.whole_years > 0,
        median = s.veto.median_annual_return;
  if (dev !== null && dev > 0 && ((held !== null && held < 0) || (years && median !== null && median < 0))) return "sign_flip";
  if (held !== null && held > 0 && !vetoNotRun(row) && (years ? median !== null && median > 0 : !missingYears(s.missing).length)) return "positive_outside";
  return "other";
}

/** Each cause class's name and what it means. */
export const CAUSES_SAID: Record<Cause, readonly [string, string]> = {
  sign_flip: ["Sign flip", "Sign flip: the development period made money, the whole veto years' median or the holdout lost it"],
  positive_outside: ["Positive outside development", "Positive outside development: the holdout and the whole veto years' median both made money"],
  other: ["Other", "Other: neither a sign flip nor positive outside development"],
};

/** The sort key of a row and whether higher is better: the holdout's drawdown sorts lowest first, the rest highest
 *  first. */
function key(r: HistoryRow, by: Exclude<Order, "development" | "verdict">): number | null {
  const s = r.summary;
  if (by === "median") return s?.veto.median_annual_return ?? null;
  if (by === "holdout_return") return s?.holdout.annual_return ?? null;
  if (by === "holdout_drawdown") return s?.holdout.mark_max_drawdown == null ? null : -s.holdout.mark_max_drawdown;
  return r.cells.find((c) => c.kind === "holdout" && counted(c) && c.measures)?.measures?.sharpe_365 ?? null;
}

/** How many of the two parts (the veto years, the holdout) a row has a reading of: within a verdict and an equal
 *  holdout deflated Sharpe, a row read on more parts comes first. */
export const partsRead = (r: HistoryRow) => { const s = r.summary;
  return s ? Number(s.veto.worst_annual_return != null) + Number(s.holdout.annual_return != null) : 0; };

/** A verdict's place in the verdict order: passing rows, then failing, then undecided ones (no summary included). */
const GROUP_RANK = (r: HistoryRow) => { const v = verdictOf(r); return v === true ? 0 : v === false ? 1 : 2; };
/** The holdout's deflated Sharpe with prior trials, the one its gate reads; null when it cannot be computed. */
export const holdoutDsr = (r: HistoryRow): number | null => r.summary?.holdout.deflated_sharpe_with_prior_trials ?? null;

/** The rows in the order chosen. By verdict: passing, failing, undecided, then by the holdout's deflated Sharpe with
 *  prior trials within each (highest first), ties broken by the parts read (both before one). The others: as the
 *  command gives them (development-period Sharpe), by the median whole-year return, the counted holdout's annual
 *  return or Sharpe (highest first) or its max drawdown (lowest first). Unknowns last, ties keep the command's order. */
export function ordered(rows: readonly HistoryRow[], by: Order): HistoryRow[] {
  if (by === "development") return [...rows];
  const cmp = (a: HistoryRow, b: HistoryRow): number => {
    if (by === "verdict") {
      const g = GROUP_RANK(a) - GROUP_RANK(b);
      if (g) return g;
      const x = holdoutDsr(a), y = holdoutDsr(b);
      return (x === null && y === null ? 0 : x === null ? 1 : y === null ? -1 : y - x) || partsRead(b) - partsRead(a);
    }
    const x = key(a, by), y = key(b, by);
    return x === null && y === null ? 0 : x === null ? 1 : y === null ? -1 : y - x;
  };
  return rows.map((r, i) => [r, i] as const).sort(([a, i], [b, j]) => cmp(a, b) || i - j).map(([r]) => r);
}

/** The picked replay's version when Details shows one of its trials and the version is a participant on the page; null
 *  otherwise. */
export function pickedWay(lines: readonly HistoryLine[], picked: { version: string | null; trial: number | null }): string | null {
  const { version, trial } = picked;
  if (!version || trial === null) return null;
  return lines.some((l) => l.rows.some((r) => r.candidate === version)) ? version : null;
}
