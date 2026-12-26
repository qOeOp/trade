// What the History page says beside its readings, from `research history` as it is: why a run is invalid, where a
// verdict of the closing rule fails, the line's verdicts counted, and the holdout's years.
import { pct } from "../lib/format";
import type { HistoryLine, HistoryRow, HoldoutYear } from "../lib/historyApi";

/** A cause's short word, its tile word where that is narrower, and its sentence; an unknown one is shown as it came. */
const CAUSE_WORDS: Record<string, readonly [string, string, string]> = {
  UNPROTECTED_POSITION: ["No stop", "No stop", "a position was held without its reduce-only stop"],
  FILL_ABOVE_BAR_VOLUME: ["Fill > volume", "Fill>volume", "a fill exceeded its minute's traded volume (the fill model the corrected image fixes)"],
  WARMUP_INSUFFICIENT: ["No warm-up", "No warm-up", "no contract held the declared warm-up"],
  INTEGRITY_REPORTED_FAILED: ["Integrity", "Integrity", "the run's integrity check failed (a denied or rejected order, the strategy's own check, ...)"],
  RUNNER_INTEGRITY_FAILED: ["Integrity", "Integrity", "the run's integrity check failed (a denied or rejected order, the strategy's own check, ...)"],
};
/** An invalid run's causes as distinct words, in the API's order. */
export const causeNames = (causes: readonly string[] | undefined): string[] => [...new Set((causes ?? []).map((c) => CAUSE_WORDS[c]?.[0] ?? c))];
/** The causes in words, joined: "No stop + Fill > volume"; "Invalid" without any. */
export const causeWord = (causes: readonly string[] | undefined): string => causeNames(causes).join(" + ") || "Invalid";
/** A cause's word on a tile or under a column, narrow enough for one: "Fill>volume". */
export const tileWord = (name: string): string => Object.values(CAUSE_WORDS).find((w) => w[0] === name)?.[1] ?? name;
/** The causes on an invalid tile: one word, or how many there are (the tip names them). */
export function tileCause(causes: readonly string[] | undefined): string {
  const names = causeNames(causes);
  return names.length > 2 ? `${names.length} causes` : names.length === 2 ? "both" : tileWord(names[0] ?? "");
}
export const causeSentences = (causes: readonly string[] | undefined): string[] =>
  (causes ?? []).map((c) => CAUSE_WORDS[c] ? `${c}: ${CAUSE_WORDS[c][2]}` : c);

export type Part = "veto" | "holdout";
/** The closing rule's holdout gate (report/closing_rule.py HOLDOUT_DEFLATED_SHARPE): the holdout's deflated Sharpe
 *  with prior trials at least this. A veto year passes at an annual return of at least 0. */
export const HOLDOUT_GATE = 0.5;
/** A failing part and what it fails on, in words. */
export type Failure = { part: Part | "development"; words: string };
/** The closing rule's development gate (DEVELOPMENT_DEFLATED_SHARPE): the research run's deflated Sharpe at least this. */
const DEVELOPMENT_GATE = 0.5;

/** Where each part already judged failing fails, also while the combined verdict waits on another reading: the
 *  development by its deflated Sharpe, the veto years by their losing whole years and the worst of them, the holdout by its deflated Sharpe with prior trials. */
export function failures(row: HistoryRow): Failure[] {
  const s = row.summary;
  if (!s) return [];
  const found: Failure[] = [], dev = s.development;
  if (dev.passes === false && dev.deflated_sharpe != null) found.push({ part: "development", words: `Development DSR ${dev.deflated_sharpe.toFixed(2)} < ${DEVELOPMENT_GATE.toFixed(2)}` });
  if (s.veto.passes === false) found.push({ part: "veto", words: `Veto ${s.veto.losing_years} losing ${s.veto.losing_years === 1 ? "year" : "years"}, worst ${pct(s.veto.worst_annual_return)}` });
  const dsr = s.holdout.deflated_sharpe_with_prior_trials;
  if (s.holdout.passes === false && dsr != null) found.push({ part: "holdout", words: `Holdout DSR ${dsr.toFixed(2)} < ${HOLDOUT_GATE.toFixed(2)}` });
  return found;
}

/** A row's combined verdict: true passes, false fails, null undecided (no summary included). */
export const verdictOf = (row: HistoryRow): boolean | null => row.summary?.passes ?? null;

/** The line's rows by their verdict: passing, failing, undecided (no summary counts as undecided). */
export function verdictCounts(line: HistoryLine): { passes: number; fails: number; undecided: number } {
  const of = (v: boolean | null) => line.rows.filter((r) => verdictOf(r) === v).length;
  return { passes: of(true), fails: of(false), undecided: line.rows.length - of(true) - of(false) };
}

/** The holdout's year `index` (0 or 1) of a row, or null. */
export const holdoutYear = (row: HistoryRow, index: number): HoldoutYear | null =>
  row.cells.find((c) => c.kind === "holdout")?.years?.[index] ?? null;
