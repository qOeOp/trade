// A version's stages as the Runs page shows them: its backtest (the line's research replay), its paper
// runs. The page describes one stage at a time and one paper run of the version (a chain
// of runs, chain.ts, standing as one); what the user picked wins while it still exists.
import { runKey, type PaperRun } from "../lib/paperApi";
import { ACTIVE, chainStart, createdNs, latestOf } from "./chain";
import type { Candidate, Trial } from "./types";
import type { Backtest } from "./backtest";
import type { Stretch } from "./stretches";

export type Stage = "backtest" | "paper" | "live";
/** The stages a version's chart draws: Live has its own canvas. */
type Drawn = Exclude<Stage, "live">;

/** Charts use the same stage as Details and Trades. A backtest never changes a paper account's basis. */
export function chartHistory(stage: Drawn, stretches: readonly Stretch[], backtest: Backtest | null): { stretches: readonly Stretch[]; backtest: Backtest | null } {
  return stage === "backtest" ? { stretches: [], backtest } : { stretches, backtest: null };
}

const startedNs = (r: PaperRun) => chainStart([r]) ?? createdNs(r);

/** The research trial a version's readings come from: its latest with a run (one still open or killed says nothing). */
export const lastRun = (c: Candidate): Trial | null => (c.trials ?? []).filter((t) => t.purpose === "research" && t.status !== null).at(-1) ?? null;

/** The purposes whose replay seals a run (ledger.trials.RUN_PURPOSES); a precheck or explore replay seals none. */
export const RUN_PURPOSES: ReadonlySet<string> = new Set(["research", "history"]);

/** A trial the backtest stage can draw: a sealed run (research or a line-close history segment) with
 *  economic evidence. */
export const drawable = (t: Trial) => RUN_PURPOSES.has(t.purpose) && t.eligible === true;

/** The replay the backtest stage draws: the one picked (`chosen`) while it can be, else the version's last
 *  research replay with economic evidence. */
export const backtestTrial = (trials: readonly Trial[], chosen: number | null = null): Trial | null =>
  trials.find((t) => t.trial_id === chosen && drawable(t)) ?? [...trials].reverse().find((t) => t.purpose === "research" && drawable(t)) ?? null;

/** The run a version shows until one is picked: its running chain, else the run that started last. */
export function defaultRun(mine: readonly PaperRun[]): PaperRun | null {
  const running = mine.filter((r) => ACTIVE.has(r.state));
  const from = running.length ? running : mine;
  return from.reduce<PaperRun | null>((best, r) => (!best || startedNs(r) > startedNs(best) ? r : best), null);
}

/** The run shown for `version`: the one picked (`chosen`) while it is the version's, else its default;
 *  without a version only the picked run, which declares none of this line's. A run continued since
 *  stands as its chain's latest. */
export function shownRun(runs: readonly PaperRun[], version: string | null, chosen: string | null): PaperRun | null {
  const picked = runs.find((r) => runKey(r) === chosen) ?? null;
  if (version === null) return picked && latestOf(picked, runs);
  const run = picked?.candidate === version ? picked : defaultRun(runs.filter((r) => r.candidate === version));
  return run && latestOf(run, runs);
}

/** The stage shown: the one picked while the version has it, else paper when it has a
 *  run, else its backtest; null when it has neither. */
export function stageOf(chosen: Drawn | null, has: { backtest: boolean; paper: boolean }): Drawn | null {
  if (chosen && has[chosen]) return chosen;
  return has.paper ? "paper" : has.backtest ? "backtest" : null;
}

/** A run's contracts as the page names them: "BTCUSDT", "BTCUSDT, ETHUSDT", "12 contracts". */
export const contracts = (symbols: readonly string[]) => (symbols.length > 2 ? `${symbols.length} contracts` : symbols.join(", "));

/** The stage's name as the page writes it, after the version it belongs to: "Backtest · trial 200", "Paper · BTCUSDT". */
export function stageName(stage: Drawn, trial: Trial | null, run: PaperRun | null): string {
  if (stage === "backtest") return `Backtest · trial ${trial?.trial_id ?? ""}`;
  return run ? `Paper${run.machine ? ` on ${run.machine}` : ""} · ${contracts(run.symbols)}` : "Paper · no run";
}
