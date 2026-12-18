// What the History page says beside its readings, from `research history` as it is: why a run is invalid, where a
// verdict falls short of the targets, how far a row is from them, the line's verdicts counted, and the holdout's years.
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

type Targets = HistoryLine["targets"];
export type Part = "veto" | "holdout";
/** One target a judged part falls short of: its reading, the target and the gap (reading minus target). */
export type Shortfall = { part: Part; measure: "return" | "DD"; value: number; target: number; gap: number };

/** Where each part already judged short of the targets falls short, also while the combined verdict waits on another reading. */
export function shortfalls(row: HistoryRow, targets: Targets): Shortfall[] {
  const s = row.summary;
  if (!s || !targets) return [];
  const found: Shortfall[] = [], { annual_return: ret, max_drawdown: dd } = targets;
  const part = (name: Part, r: number | null | undefined, d: number | null | undefined) => {
    if (ret != null && r != null && r < ret) found.push({ part: name, measure: "return", value: r, target: ret, gap: r - ret });
    if (dd != null && d != null && d > dd) found.push({ part: name, measure: "DD", value: d, target: dd, gap: d - dd });
  };
  if (s.veto.meets_targets === false) part("veto", s.veto.median_annual_return, s.veto.worst_mark_max_drawdown);
  if (s.holdout.meets_targets === false) part("holdout", s.holdout.annual_return, s.holdout.mark_max_drawdown);
  return found;
}
/** A shortfall in words: "Holdout DD 18.67% > 15.00%". */
export const shortfallWords = (f: Shortfall): string =>
  `${f.part === "veto" ? "Veto" : "Holdout"} ${f.measure} ${pct(f.value)} ${f.measure === "return" ? "<" : ">"} ${pct(f.target)}`;

/** How far a row is from both targets: the return it lacks plus the drawdown over the limit, summed over the veto
 *  years and the holdout, each where it is read; null without any reading or targets. Zero meets both. */
export function gap(row: HistoryRow, targets: Targets): number | null {
  const s = row.summary;
  if (!s || !targets || targets.annual_return == null || targets.max_drawdown == null) return null;
  const { annual_return: ar, max_drawdown: md } = targets;
  const parts = [[s.veto.median_annual_return, s.veto.worst_mark_max_drawdown], [s.holdout.annual_return, s.holdout.mark_max_drawdown]]
    .filter((p): p is [number, number] => p[0] != null && p[1] != null);
  return parts.length ? parts.reduce((sum, [r, d]) => sum + Math.max(0, ar - r) + Math.max(0, d - md), 0) : null;
}

/** A row's combined verdict: true meets, false misses, null undecided (no summary included). */
export const verdictOf = (row: HistoryRow): boolean | null => row.summary?.meets_targets ?? null;

/** The line's rows by their verdict: meeting, missing, undecided (no summary counts as undecided). */
export function verdictCounts(line: HistoryLine): { meets: number; misses: number; undecided: number } {
  const of = (v: boolean | null) => line.rows.filter((r) => verdictOf(r) === v).length;
  return { meets: of(true), misses: of(false), undecided: line.rows.length - of(true) - of(false) };
}

/** The holdout's year `index` (0 or 1) of a row, or null. */
export const holdoutYear = (row: HistoryRow, index: number): HoldoutYear | null =>
  row.cells.find((c) => c.kind === "holdout")?.years?.[index] ?? null;
