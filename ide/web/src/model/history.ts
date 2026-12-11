// The History page's heatmap (docs/plans/line-close-history-test-20261110.zh.md 4) from `research history` as it is:
// rows are each closed line's participants, grouped by line; columns the calendar years every line's veto
// segments fall in (shared, so lines compare), then the development period, the holdout and the forward part.
// Everything shown is read from the command; nothing is derived here but layout, order, colour and the display-only
// cause class (cause).
import type { HistoryCell, HistoryDrawdown, HistoryLine, HistoryRow, HistorySummary } from "../lib/historyApi";
import { rangesOf, stepOf, type Step } from "./heat";

export type Metric = "annual_return" | "mark_max_drawdown" | "sharpe_365";
export type Order = "development" | "median" | "sharpe_upper" | "holdout_return" | "holdout_sharpe" | "holdout_drawdown";
export type Cause = "sign_flip" | "positive_outside" | "other";
export type Column = { id: string; label: string; kind: "year" | "development" | "holdout" | "forward" };

/** The shared columns: every veto year of every line, oldest first, then the three segments after them. */
export function columns(lines: readonly HistoryLine[]): Column[] {
  const years = [...new Set(lines.flatMap((l) => l.rows.flatMap((r) => r.cells.filter((c) => c.kind === "veto").map((c) => c.label))))].sort();
  return [...years.map((y): Column => ({ id: y, label: y, kind: "year" })),
          { id: "development", label: "Development", kind: "development" }, { id: "holdout", label: "Holdout", kind: "holdout" },
          { id: "forward", label: "Forward", kind: "forward" }];
}

/** A row's cell in a column: its veto run of that year, its research run (development), its holdout or forward run. */
export function cellAt(row: HistoryRow, column: Column): HistoryCell | null {
  if (column.kind === "development") return row.development;
  if (column.kind === "year") return row.cells.find((c) => c.kind === "veto" && c.label === column.id) ?? null;
  return row.cells.find((c) => c.kind === column.kind) ?? null;
}

/** Whether a cell is counted: not under `short_days`, and not a holdout the market's end cut before the planned
 *  holdout's end (`cut`); for a holdout this is report/history.py's _countable. */
export const counted = (cell: HistoryCell): boolean => !cell.short && !cell.cut;

/** A cell's words without measures: its run is invalid, or there is none yet (a trial `line history` registered whose
 *  run is under way or was interrupted: the ledger cannot tell them apart, so neither is called running). */
export const unreadLabel = (cell: HistoryCell): string => (cell.status === "invalid" ? "Invalid" : "No run");

/** The drawdown rule's reading of a cell, if the verdict read it: a whole veto year's (`veto LABEL`) or the counted
 *  holdout's entry in the summary's `falsification.drawdowns`, else null. */
export function drawdownOf(row: HistoryRow, cell: HistoryCell | null): HistoryDrawdown | null {
  if (!cell || !row.summary || !counted(cell) || !cell.measures) return null;
  const segment = cell.kind === "veto" && cell.whole_year ? `veto ${cell.label}` : cell.kind === "holdout" ? "holdout" : null;
  return segment ? row.summary.falsification.drawdowns.find((d) => d.segment === segment) ?? null : null;
}

/** `holdout_prior_trials` as the API gives it: the count of counted trials in this ledger that already searched the line's
 *  holdout (its own history trials left out), or null when the API gave none (before the line's first research trial,
 *  or an older server). Zero is a count: none was counted here, which says nothing of searches outside the ledger. */
export const priorTrials = (line: HistoryLine): number | null => line.holdout_prior_trials?.trials ?? null;

/** The earlier searches by line and purpose, one phrase each ("rsi-twin, history: 2 trials"; "no line" for a trial on none). */
export const priorGroups = (line: HistoryLine): string[] =>
  (line.holdout_prior_trials?.by_line ?? []).map((g) => `${g.line ?? "no line"}, ${g.purpose}: ${g.trials} ${g.trials === 1 ? "trial" : "trials"}`);

/** A summary's `missing` in words, in the API's order: "veto 2022" is the 2022 veto year, the others the control run and
 *  a countable holdout, then a rule that could not read (`sharpe`, `development`); a name this page does not know is
 *  shown as it came. */
export const missingWords = (missing: readonly string[] | undefined): string[] =>
  (missing ?? []).map((m) => m.startsWith("veto ") ? `the ${m.slice(5)} veto year` : m === "control" ? "the control run"
    : m === "holdout" ? "a countable holdout" : m === "sharpe" ? "a Sharpe bound (the pooled series is all zero or short)"
    : m === "development" ? "a drawdown limit (the development run is too short)" : m);
/** The veto years among `missing`, as "the 2022 veto year". */
export const missingYears = (missing: readonly string[] | undefined): string[] => missingWords((missing ?? []).filter((m) => m.startsWith("veto ")));
/** "a", "a and b", "a, b and c". */
export const listed = (items: readonly string[]): string => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

/** A segment's name in words: "veto 2022" is the 2022 veto year. */
const segmentWords = (segment: string): string => (segment.startsWith("veto ") ? `the ${segment.slice(5)} veto year` : `the ${segment}`);

/** The drawdown rule's hover: each segment read, its daily-close drawdown against the 99% limit drawn from the
 *  development run, the surprises first named; the veto years without a reading (`missing`) and those the participant's
 *  data does not cover (`uncovered`), which it did not read. */
export function drawdownTip(s: HistorySummary): string {
  const drawn = s.falsification.drawdowns, years = missingYears(s.missing), uncovered = s.veto.uncovered ?? [];
  const surprises = drawn.filter((d) => d.surprise).map((d) => segmentWords(d.segment));
  const lead = surprises.length ? `A drawdown surprise on ${listed(surprises)}: deeper than 99% of same-length paths drawn from the development run`
    : drawn.length ? "No drawdown surprise: every segment read within 99% of same-length paths drawn from the development run" : "No segment read";
  const each = drawn.map((d) => `${segmentWords(d.segment)} ${pct(d.drawdown)} (limit ${pct(d.limit)})`);
  return [lead, ...(each.length ? [`Daily-close drawdowns: ${each.join("; ")}`] : []),
          ...(years.length ? [`Not read yet: ${listed(years)}`] : []),
          ...(uncovered.length ? [`Not read: ${listed(uncovered)}, which this participant's data does not cover whole`] : [])].join(". ");
}

/** The Sharpe rule's hover: the bound and the days it pools, or why it was not read (a reading missing). */
export function sharpeTip(s: HistorySummary): string {
  const f = s.falsification;
  if (f.sharpe_upper == null) return f.days == null ? "Not read: the Sharpe rule pools every whole veto year and the holdout, so it waits for each reading"
    : "No bound: fewer than two blocks of days, or a series that never varies (a steady gain or loss is read by its sign)";
  return `The one-sided 95% upper bound of the annual Sharpe ratio over ${f.days} pooled days of the whole veto years and the holdout (block bootstrap): ${f.sharpe_upper < 0 ? "below zero, so falsified" : "not below zero"}`;
}

/** The power beside the verdict in words: how often the Sharpe rule falsifies a strategy with a true annual Sharpe ratio
 *  of 1, and of 0, over the pooled days. */
export function powerTip(s: HistorySummary): string | null {
  const p = s.falsification.power;
  return p ? `Over ${p.days} pooled days the Sharpe rule falsifies a strategy whose true annual Sharpe ratio is 1 ${pct2(p.sharpe_1)} of the time, and one whose ratio is 0 ${pct2(p.sharpe_0)} of the time (${p.method}). A weak filter by design: it stops what clearly broke`
    : null;
}
const pct2 = (v: number) => `${(v * 100).toFixed(v < 0.01 ? 2 : 1)}%`;
const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

/** A cell's other history trials of its segment (`superseded`) in words, or null when it has none. They may come
 *  before the shown run (an invalid one replayed again) or after it (a rerun that never ran), so the words say neither. */
export const supersededWords = (cell: HistoryCell): string | null =>
  cell.superseded?.length ? `Other trial${cell.superseded.length === 1 ? "" : "s"} of this segment: ${listed(cell.superseded.map(String))}, kept in the ledger` : null;

/** The verdict's hover: what falsified it and on what, or, with readings missing (`missing`), the drawdown surprise
 *  that decides it whatever they hold (#3895), else that it is undecided; an unfalsified verdict says what it read and
 *  that the test does not accept a candidate. */
export function combinedTip(s: HistorySummary): string {
  const lacks = missingWords(s.missing), part = s.judged_on === "holdout" ? "holdout" : s.judged_on === "veto" ? "veto years" : "veto years and the holdout";
  const by = s.falsification.falsified_by.map((f) => (f === "sharpe" ? "the Sharpe bound" : `a drawdown surprise on ${segmentWords(f.slice(9))}`));
  if (s.state === "falsified") return `Falsified by ${listed(by)} (judged on the ${part})${lacks.length ? `, which no reading of ${listed(lacks)} can change` : ""}`;
  if (lacks.length) return `Undecided: no reading of ${listed(lacks)}. A verdict needs every reading it is defined on, unless a drawdown surprise already falsifies it`;
  if (s.state === "unfalsified") return `Not falsified on the ${s.judged_on === "holdout" ? "holdout alone: no whole veto year counts" : part}. The test only rejects what clearly broke; it does not accept a candidate`;
  return "Nothing countable to judge";
}

const EDGES = [0.02, 0.15, 0.4] as const, DRAWDOWN_EDGES = [0.05, 0.15, 0.3] as const, SHARPE_EDGES = [0.25, 1, 2] as const;
const percent = (v: number) => `${Math.round(v * 100)}%`;
/** The colour step of an annual return: grey within ±2%, then ±1 to ±3 at 15% and 40%. */
export const returnStep = (value: number | null | undefined): Step | null => stepOf(value, EDGES);
export const RETURN_RANGES = rangesOf(EDGES, percent);

/** A cell's colour step by the measure shown: the annual return as returnStep; the max drawdown (a positive fraction)
 *  only on the down side, grey under 5% and deeper at 15% and 30%; the Sharpe by sign, grey within ±0.25, then 1 and 2. */
export function metricStep(metric: Metric, m: NonNullable<HistoryCell["measures"]>): Step | null {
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

/** The order a column's header sorts the rows by, if any: the development period by its Sharpe (the command's order),
 *  the holdout by the measure shown, the median whole-year return and the Sharpe upper bound. */
export function headerOrder(column: string, metric: Metric): Order | null {
  if (column === "development") return "development";
  if (column === "holdout") return metric === "annual_return" ? "holdout_return" : metric === "sharpe_365" ? "holdout_sharpe" : "holdout_drawdown";
  return column === "Median" ? "median" : column === "Sharpe UB" ? "sharpe_upper" : null;
}

/** A row with no edge, hidden unless asked for (3.7, P3): the verdict falsifies it (a missing reading included: #3895) and
 *  neither part outside the development period made money: its whole veto years' median annual return (when the test
 *  has whole years) and its holdout's annual return are each at most 0. A row the verdict does not falsify, leaves
 *  undecided or voids (no summary) is never hidden. */
export function noEdge(row: HistoryRow): boolean {
  const s = row.summary;
  if (s?.state !== "falsified") return false;
  const veto = s.veto.whole_years === 0 || (s.veto.median_annual_return ?? Infinity) <= 0;
  return veto && (s.holdout.annual_return ?? Infinity) <= 0;
}

/** A row's cause class, for display only, derived from its readings: `sign_flip` when the development period made money
 *  but the whole veto years' median or the holdout lost it; `positive_outside` when the holdout and the whole veto
 *  years' median (if the test has whole years) both made money; `other` for the rest (a development period that lost,
 *  a flat or missing reading, or no summary). */
export function cause(row: HistoryRow): Cause {
  const s = row.summary;
  if (!s) return "other";
  const dev = row.development.measures?.annual_return ?? null, held = s.holdout.annual_return, years = s.veto.whole_years > 0,
        median = s.veto.median_annual_return;
  if (dev !== null && dev > 0 && ((held !== null && held < 0) || (years && median !== null && median < 0))) return "sign_flip";
  if (held !== null && held > 0 && (!years || (median !== null && median > 0))) return "positive_outside";
  return "other";
}

/** Each cause class's name and what it means. */
export const CAUSES_SAID: Record<Cause, readonly [string, string]> = {
  sign_flip: ["Sign flip", "Sign flip: the development period made money, the whole veto years' median or the holdout lost it"],
  positive_outside: ["Positive outside development", "Positive outside development: the holdout and the whole veto years' median both made money"],
  other: ["Other", "Other: neither a sign flip nor positive outside development"],
};

/** The sort key of a row and whether higher is better: the holdout's drawdown sorts lowest first, the rest highest first. */
function key(r: HistoryRow, by: Exclude<Order, "development">): number | null {
  const s = r.summary;
  if (by === "median") return s?.veto.median_annual_return ?? null;
  if (by === "sharpe_upper") return s?.falsification.sharpe_upper ?? null;
  if (by === "holdout_return") return s?.holdout.annual_return ?? null;
  if (by === "holdout_drawdown") return s?.holdout.mark_max_drawdown == null ? null : -s.holdout.mark_max_drawdown;
  return r.cells.find((c) => c.kind === "holdout" && counted(c) && c.measures)?.measures?.sharpe_365 ?? null;
}

/** The rows in the order chosen: as the command gives them (development-period Sharpe), by the median whole-year return,
 *  the Sharpe upper bound, the counted holdout's annual return or Sharpe (highest first) or its max drawdown (lowest first);
 *  unknowns last, ties keep the command's order. */
export function ordered(rows: readonly HistoryRow[], by: Order): HistoryRow[] {
  if (by === "development") return [...rows];
  return rows.map((r, i) => [r, i] as const).sort(([a, i], [b, j]) => {
    const x = key(a, by), y = key(b, by);
    return x === null && y === null ? i - j : x === null ? 1 : y === null ? -1 : y - x || i - j;
  }).map(([r]) => r);
}

/** The picked replay's way on: its line, its version and whether out-of-sample validation may be asked for
 *  (`research-round`'s validation reference): its row's verdict is unfalsified and no line's row of the same source is
 *  falsified, which report/history.py's decision reads as falsified and registration refuses (CANDIDATE_FALSIFIED);
 *  none with nothing picked. The row is the one holding the picked trial, else the
 *  version's first. */
export function pickedWay(lines: readonly HistoryLine[], picked: { version: string | null; trial: number | null }):
  { line: string; version: string; validate: boolean } | null {
  const { version, trial } = picked;
  if (!version || trial === null) return null;
  const holds = (r: HistoryRow) => r.development.trial_id === trial || r.cells.some((c) => c.trial_id === trial);
  const rows = lines.flatMap((l) => l.rows.filter((r) => r.candidate === version).map((r) => [l, r] as const));
  const [line, row] = rows.find(([, r]) => holds(r)) ?? rows[0] ?? [];
  if (!line || !row) return null;
  const falsified = lines.some((l) => l.rows.some((r) => r.source_sha256 === row.source_sha256 && r.summary?.state === "falsified"));
  return { line: line.line, version, validate: row.summary?.state === "unfalsified" && !falsified };
}

/** What Validate… puts in the Agent's message box, for the user to send: registering a validation writes the ledger,
 *  which only the Agent does, after it has read the verdict and proposed a window rule and universe. */
export const validationAsk = (line: string, version: string): string =>
  `On the Line-close history page I picked ${version} of line ${line}: its closing history test did not falsify it. ` +
  "I want to register out-of-sample validation for it. Read its verdict in `research history`, then propose a window rule and universe.";
