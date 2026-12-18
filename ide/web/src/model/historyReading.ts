// What the History page says beside its readings, from `research history` as it is: why a run is invalid, where a
// verdict falls short of the targets, how far a row is from them, the line's verdicts counted, and the holdout's years.
import { pct } from "../lib/format";
import type { HistoryLine, HistoryRow, HoldoutYear } from "../lib/historyApi";

/** A cause's short tile word and its sentence; an unknown one is shown as it came. */
const CAUSE_WORDS: Record<string, readonly [string, string]> = {
  UNPROTECTED_POSITION: ["No stop", "a position was held without its reduce-only stop"],
  FILL_ABOVE_BAR_VOLUME: ["Fill > volume", "a fill exceeded its minute's traded volume (the fill model the corrected image fixes)"],
  WARMUP_INSUFFICIENT: ["No warm-up", "no contract held the declared warm-up"],
  INTEGRITY_REPORTED_FAILED: ["Integrity", "the run's integrity check failed (a denied or rejected order, the strategy's own check, ...)"],
  RUNNER_INTEGRITY_FAILED: ["Integrity", "the run's integrity check failed (a denied or rejected order, the strategy's own check, ...)"],
};
export function causeWord(causes: readonly string[] | undefined): string {
  const [word, ...rest] = [...new Set((causes ?? []).map((c) => CAUSE_WORDS[c]?.[0] ?? c))];
  if (word === undefined) return "Invalid";
  return rest.length ? `${word} +${rest.length}` : word;
}
export const causeSentences = (causes: readonly string[] | undefined): string[] =>
  (causes ?? []).map((c) => CAUSE_WORDS[c] ? `${c}: ${CAUSE_WORDS[c][1]}` : c);

type Targets = HistoryLine["targets"];
/** Where each part already judged short of the targets falls short, also while the combined verdict waits on another reading: "Holdout DD 18.67% > 15.00%", "Veto return 5.34% < 20.00%". */
export function shortfalls(row: HistoryRow, targets: Targets): string[] {
  const s = row.summary;
  if (!s || !targets) return [];
  const found: string[] = [], { annual_return: ret, max_drawdown: dd } = targets;
  const part = (name: string, r: number | null | undefined, d: number | null | undefined) => {
    if (ret != null && r != null && r < ret) found.push(`${name} return ${pct(r)} < ${pct(ret)}`);
    if (dd != null && d != null && d > dd) found.push(`${name} DD ${pct(d)} > ${pct(dd)}`);
  };
  if (s.veto.meets_targets === false) part("Veto", s.veto.median_annual_return, s.veto.worst_mark_max_drawdown);
  if (s.holdout.meets_targets === false) part("Holdout", s.holdout.annual_return, s.holdout.mark_max_drawdown);
  return found;
}

/** Which target one judged part ("Veto" or "Holdout") falls short of, for its cell's fixed slots; the numbers are in
 *  `shortfalls`. */
export const shortOf = (row: HistoryRow, targets: Targets, part: "Veto" | "Holdout"): { ret: boolean; dd: boolean } => {
  const found = shortfalls(row, targets).filter((f) => f.startsWith(`${part} `));
  return { ret: found.some((f) => f.includes(" return ")), dd: found.some((f) => f.includes(" DD ")) };
};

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

/** The line's rows by their verdict: meeting, missing, undecided (no summary counts as undecided). */
export function verdictCounts(line: HistoryLine): { meets: number; misses: number; undecided: number } {
  const of = (v: boolean | null | undefined) => line.rows.filter((r) => (r.summary?.meets_targets ?? null) === v).length;
  return { meets: of(true), misses: of(false), undecided: line.rows.length - of(true) - of(false) };
}

/** The holdout's year `index` (0 or 1) of a row, or null. */
export const holdoutYear = (row: HistoryRow, index: number): HoldoutYear | null =>
  row.cells.find((c) => c.kind === "holdout")?.years?.[index] ?? null;
