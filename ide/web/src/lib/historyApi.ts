// Every closed or closing line's history test (`research history`), from the page's own server under /api/history at
// the head or a full ledger commit (ide/research_graph/serve.py). Shapes as report/history.py writes them.
import { getJson } from "./transport";

type HistoryMeasures = {
  annual_return: number | null; mark_max_drawdown: number | null; sharpe_365: number | null; cycles: number | null; plan_win_rate: number | null;
  /** The lowest daily-close return of the segment's trading window: a reading only. */
  worst_day_return: number | null;
};
/** One history run (a veto year, the control, the holdout or the forward part) or the research run itself
 *  (`development`); measures only for a passed run. `cut`: a holdout that ends before the planned holdout's end or the
 *  market's end, read in no summary. */
export type HistoryCell = {
  trial_id: number; kind: "veto" | "control" | "holdout" | "forward" | "development"; label: string;
  trade_start: string; trade_end: string; status: "passed" | "invalid" | null; whole_year: boolean; short: boolean; untradable: boolean; cut: boolean;
  measures?: HistoryMeasures;
  /** Whether the segment passes its gate of the closing rule on its own, set by report/history.py on the cells a
   *  verdict reads: a whole veto year of its full length (its annual return at least 0), the countable holdout (its
   *  deflated Sharpe with prior trials at least 0.5; null when that cannot be computed, or would pass though equity reached zero); absent on every other cell. */
  passes?: boolean | null;
  /** The segment's other history trials (one replayed again after an invalid run, or run before the test moved to `image`), kept in the
   *  ledger; absent on the development cell. */
  superseded?: number[];
  /** An invalid run's causes: audit finding kinds (UNPROTECTED_POSITION, FILL_ABOVE_BAR_VOLUME), refusal codes. */
  causes?: string[];
  /** The holdout's years from its start, each annualised with its daily-close drawdown: they decide nothing. */
  years?: HoldoutYear[];
};
export type HoldoutYear = { label: string; days: number; short?: boolean; annual_return: number | null; close_drawdown: number | null };
/** The closing rule's verdicts (report/closing_rule.py): the development part passes when the research run's deflated
 *  Sharpe at the line's effective trial count reaches 0.5; the veto part fails on any whole veto year (of SHORT_DAYS or
 *  more) with an annual return below 0; the holdout passes when its deflated Sharpe with prior trials reaches 0.5,
 *  undecided when that cannot be computed, or would pass though equity reached zero (a veto year there is lost).
 *  Annual returns, drawdowns and worst days are otherwise readings only. */
export type HistorySummary = {
  development: { deflated_sharpe: number | null; passes: boolean | null };
  veto: { whole_years: number; profitable_years: number; losing_years: number; median_annual_return: number | null; worst_annual_return: number | null;
          worst_mark_max_drawdown: number | null; worst_day_return: number | null; passes: boolean | null;
          /** Whole years of the line (their labels) this participant's data does not cover whole: read in no verdict. */
          uncovered?: string[] };
  holdout: { annual_return: number | null; mark_max_drawdown: number | null; worst_day_return: number | null; passes: boolean | null;
             deflated_sharpe: number | null;
             /** The holdout's deflated Sharpe with the line's earlier holdout searches added to its trials: the one the gate reads. */
             deflated_sharpe_with_prior_trials: number | null };
  passes: boolean | null;
  /** The parts (development, veto, holdout, joined by " and ") a failing verdict fails on or a passing one read; null undecided. */
  judged_on: string | null;
  /** What the combined verdict lacks (it is then null unless a part read fails: #3895): `development
   *  deflated Sharpe` when it cannot be computed, `veto YEAR` for a whole veto
   *  year without its reading, `control` without a control run (on a corrected image, a passed one), `holdout` without
   *  a countable holdout, `other holdouts` while another candidate's has no run, `holdout deflated Sharpe` for one whose deflated Sharpe cannot be computed or that would pass though equity reached zero. */
  missing: string[];
};
export type HistoryRow = {
  source_sha256: string; candidate: string | null; run: number; development: HistoryCell; cells: HistoryCell[];
  control_reproduces: boolean | null; summary: HistorySummary | null;
  /** The segments (their labels; the control's starts with `development`) never replayed since the candidate's holdout failed its gate: no reading and not
   *  missing. Absent from an older server. */
  not_run?: string[];
};
export type HistoryLine = {
  line: string; closed: boolean; dev_start: string; dev_end: string;
  participants: number; research_trials: number;
  /** The planned segments with something to trade, how many have a run, how many of those are invalid, and apart from
   *  them those not run since their candidate's holdout failed. */
  progress?: { segments: number; with_run: number; invalid: number; not_run?: number };
  /** The corrected runtime image the whole test moved to (`line history --runtime`); null while each run replays on its own. */
  image?: string | null;
  discount?: { trials: number; trials_with_prior?: number | null; holdouts_with_returns: number; daily_sharpe_variance: number | null };
  /** The earlier searches of the holdout (counted trials on the line's instruments overlapping it, the line's own
   *  history trials left out): those of this ledger by research line, those the ledgers of earlier version lines counted
   *  by version line; null before the line's first research trial. */
  holdout_prior_trials?: {
    trials: number; instruments: string[]; by_line: { line: string | null; purpose: string; trials: number }[];
    earlier_lines: { line: string; trials: number }[];
    /** Every earlier version line whose looks the ledger was given, overlapping or not; `note` names the earlier lines it holds none of. */
    carried_looks: { lines: { line: string; trials: number }[]; note: string | null };
  } | null;
  rows: HistoryRow[];
  /** The participants left out for want of economic evidence now (a failed source review, no real activity): no row, no
   *  reading, the reasons as `research status` gives them. Absent from a server before 20261114-13. */
  without_economic_evidence?: { source_sha256: string; candidate: string | null; run: number; reasons: string[] }[];
};
export type History = { ledger_commit: string; short_days: number; lines: HistoryLine[] };

/** The history tests, or why they cannot be read with what the product says to do about it (`next`). */
export async function fetchHistory(at: string | null): Promise<{ kind: "ready"; history: History } | { kind: "failed"; message: string; next: string[] }> {
  const read = await getJson<History>(`/api/history${at ? `?at=${encodeURIComponent(at)}` : ""}`);
  return read.kind === "ready" ? { kind: "ready", history: read.body }
    : { kind: "failed", message: read.message, next: read.kind === "refused" ? read.next : [] };
}
