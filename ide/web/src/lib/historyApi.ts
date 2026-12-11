// Every closed or closing line's history test (`research history`), from the page's own server under /api/history at
// the head or a full ledger commit (ide/research_graph/serve.py). Shapes as report/history.py writes them.
import { getJson } from "./transport";

type HistoryMeasures = {
  annual_return: number | null; mark_max_drawdown: number | null; sharpe_365: number | null; cycles: number | null; plan_win_rate: number | null;
};
/** One history run (a veto year, the control, the holdout or the forward part) or the research run itself
 *  (`development`); measures only for a passed run. `cut`: a holdout that ends before the planned holdout's end or the
 *  market's end, read in no summary. */
export type HistoryCell = {
  trial_id: number; kind: "veto" | "control" | "holdout" | "forward" | "development"; label: string;
  trade_start: string; trade_end: string; status: "passed" | "invalid" | null; whole_year: boolean; short: boolean; cut: boolean;
  measures?: HistoryMeasures;
  /** The segment's other history trials (a run `line history` replayed again after an invalid one), kept in the
   *  ledger; absent on the development cell. */
  superseded?: number[];
};
/** One segment the drawdown rule read (`veto YEAR` or `holdout`): its daily-close drawdown, the 99% quantile of the
 *  drawdowns of same-length paths drawn from the demeaned development run (null: too short a run), and whether it is
 *  deeper (a surprise, which falsifies). */
export type HistoryDrawdown = { segment: string; days: number; drawdown: number; limit: number | null; surprise: boolean };
export type HistorySummary = {
  veto: { whole_years: number; profitable_years: number; median_annual_return: number | null; worst_annual_return: number | null;
          worst_mark_max_drawdown: number | null;
          /** Whole years of the line (their labels) this participant's data does not cover whole: read in no verdict. */
          uncovered?: string[] };
  holdout: { annual_return: number | null; mark_max_drawdown: number | null; deflated_sharpe?: number | null;
             /** The holdout's deflated Sharpe with the line's earlier holdout searches added to the participants. */
             deflated_sharpe_with_prior_trials?: number | null };
  /** The two rules: the one-sided 95% upper bound of the pooled annual Sharpe ratio (null until every segment is read)
   *  with its power, the drawdown rule's segments, the rules that hold and the chance of falsifying wrongly at most. */
  falsification: { sharpe_upper: number | null; days: number | null;
                   power: { days: number; sharpe_1: number; sharpe_0: number; method: string } | null;
                   drawdowns: HistoryDrawdown[]; falsified_by: string[]; false_falsification_at_most: number };
  state: "falsified" | "unfalsified" | "undecided"; judged_on: "veto and holdout" | "veto" | "holdout" | null;
  /** What the verdict lacks (it is then undecided unless a drawdown surprise read falsifies it: #3895): `veto YEAR` for
   *  a whole veto year without a reading, `control` without a control run, `holdout` without a countable reading. */
  missing: string[];
  /** The worst mark drawdown of the research run and every passed history run. */
  worst_mark_max_drawdown: number | null;
};
export type HistoryRow = {
  source_sha256: string; candidate: string | null; run: number; development: HistoryCell; cells: HistoryCell[];
  control_reproduces: boolean | null; summary: HistorySummary | null;
};
export type HistoryLine = {
  line: string; closed: boolean; dev_start: string; dev_end: string;
  participants: number; research_trials: number;
  discount?: { trials: number; trials_with_prior?: number | null; holdouts_with_returns: number; daily_sharpe_variance: number | null };
  /** The earlier searches of the holdout in this ledger (counted trials on the line's instruments overlapping it, the
   *  line's own history trials left out); null before the line's first research trial. */
  holdout_prior_trials?: { trials: number; instruments: string[]; by_line: { line: string | null; purpose: string; trials: number }[] } | null;
  rows: HistoryRow[];
  /** The participants left out for want of economic evidence now (a failed source review, no real activity): no row, no
   *  reading, the reasons as `research status` gives them. Absent from a server before 20261114-13. */
  without_economic_evidence?: { source_sha256: string; candidate: string | null; run: number; reasons: string[] }[];
};
export type History = {
  ledger_commit: string; short_days: number;
  /** The falsification rules' fixed design and what they cannot tell. */
  falsification: { block_days: number; resamples: number; seed: number; alpha: number; drawdown_quantile: number; limitation: string };
  lines: HistoryLine[];
};

/** The history tests, or why they cannot be read with what the product says to do about it (`next`). */
export async function fetchHistory(at: string | null): Promise<{ kind: "ready"; history: History } | { kind: "failed"; message: string; next: string[] }> {
  const read = await getJson<History>(`/api/history${at ? `?at=${encodeURIComponent(at)}` : ""}`);
  return read.kind === "ready" ? { kind: "ready", history: read.body }
    : { kind: "failed", message: read.message, next: read.kind === "refused" ? read.next : [] };
}
