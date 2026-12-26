// What the Runs page shows of the selected version (state/selection.ts): the stage picked, the research
// replay its backtest draws and the paper run picked (model/stage.ts), each kept per version for the session, so going back to a version finds
// them as they were (the stage also through a reload of the browser tab, so Live is not redrawn as a backtest first); and what the chart shows of the run: "equity", or a contract (null until the page
// picks one). The trades follow the chart: a contract's alone, or all on Equity.
import { lineOf, runHref, trialHref } from "../lib/lines";
import { runKey, type PaperRun } from "../lib/paperApi";
import { placeOf, type Place } from "../lib/place";
import type { Stage } from "../model/stage";
import { tabStorage } from "../lib/storage";
import { atom } from "./atom";
import { researchLines } from "./researchLines";
import { deselect, hasView, isKnown, select, selection } from "./selection";

import type { RunChoice as Choice } from "../model/runSelection";
/** Per version (the empty key: no version selected); each one's stage kept for the browser tab. */
const STAGES = "rg-stages";
const kept = (): [string, Choice][] => {
  try {
    const read: unknown = JSON.parse(tabStorage.get(STAGES) ?? "{}");
    return Object.entries(read ?? {}).filter(([, stage]) => stage === "backtest" || stage === "paper" || stage === "live").map(([version, stage]) => [version, { stage }]);
  } catch { return []; }
};
export const choices = atom<ReadonlyMap<string, Choice>>(new Map(kept()));
choices.subscribe(() => tabStorage.set(STAGES, JSON.stringify(Object.fromEntries([...choices.get()].flatMap(([version, choice]) => choice.stage ? [[version, choice.stage]] : [])))));
export const paperTab = atom<string | null>(null);

const keyOf = (version: string | null) => version ?? "";
export const choiceOf = (all: ReadonlyMap<string, Choice>, version: string | null): Choice => all.get(keyOf(version)) ?? {};

function choose(version: string | null, choice: Choice): void {
  const next = new Map(choices.get());
  next.set(keyOf(version), { ...choiceOf(next, version), ...choice });
  choices.set(next);
}

/** Automatic restoration keeps the address intent pending until its inputs arrive. */
export const restoreStage = (stage: Stage) => choose(selection.get(), { stage });

/** A new user choice supersedes a Paper link still waiting for its view or listing. */
export const chooseStage = (stage: Stage) => { forgetWanted(); restoreStage(stage); };

/** Live identities are private string IDs, never Paper's. No command is submitted. */
export function chooseLiveRun(id: string, candidate: string | null): void {
  forgetWanted();
  restoreLiveRun(id, candidate);
}

/** Rebinds the retained Live selection after a research view arrives; this is not a new intent. */
export function restoreLiveRun(id: string, candidate: string | null): void {
  const version = candidate && isKnown(candidate) ? candidate : null;
  if (version === null) deselect();
  else if (selection.get() !== version) select(version, { reveal: true });
  choose(version, { stage: "live", liveRun: id });
}

/** Shows the backtest of research replay `trial` of the selected version. */
export const chooseTrial = (trial: number) => choose(selection.get(), { stage: "backtest", trial });

/** Shows the backtest of replay `trial` (research or a line-close history segment) of `version` on line `line`: in this
 *  view when it holds the version, else on that line's page, which picks it up from the address (`trial=`). */
export function openTrial(line: string, version: string, trial: number): void {
  if (!isKnown(version)) { window.location.assign(trialHref(window.location.href, line, version, trial)); return; }
  forgetWanted();
  if (selection.get() !== version) select(version, { reveal: true });
  chooseTrial(trial);
}

/** Shows `run` and the paper stage: its version becomes the selected one first. A version of another
 *  line (lib/lines.ts lineOf) opens that line's page, the run picked there (pickWanted); one of no line
 *  leaves none selected. The chart keeps Equity, or a contract the run trades. */
export function chooseRun(run: PaperRun): void {
  const version = run.candidate !== null && isKnown(run.candidate) ? run.candidate : null;
  const line = version === null && run.candidate !== null ? lineOf(researchLines.get().lines, run.candidate) : null;
  if (line && line.name !== new URLSearchParams(window.location.search).get("line")) {
    window.location.assign(runHref(window.location.href, line.name, run.candidate!, runKey(run)));
    return;
  }
  if (version === null) deselect();
  else if (selection.get() !== version) select(version, { reveal: true });
  const tab = paperTab.get();
  if (choiceOf(choices.get(), version).run !== runKey(run) && tab !== "equity" && !run.symbols.includes(tab ?? "")) paperTab.set(null);
  choose(version, { stage: "paper", run: runKey(run) });
}

/** The Runs stage tabs, for a paper run whose version the drawn line does not hold: the backtest of `run`'s
 *  version (on `line`), on that version's page. */
export const openBacktest = (line: string, version: string, run: string) => window.location.assign(runHref(window.location.href, line, version, run, "backtest"));

/** The run the address names (`run=`, left by chooseRun opening its line) and the stage (`stage=`, left by openBacktest). */
const address = new URLSearchParams(window.location.search);
let wanted = address.get("run") || null;

/** The replay the address names (`trial=`, left by openTrial opening its line) of the version it names (`#version`):
 *  chosen for that version now, kept per version until the view shows it, and dropped from the address. */
const linked = Number(address.get("trial")) || null;
if (linked !== null) {
  const version = decodeURIComponent(window.location.hash.slice(1));
  if (version) choose(version, { stage: "backtest", trial: linked });
  const url = new URL(window.location.href);
  url.searchParams.delete("trial");
  history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
}

/** Consumes only the pending link identity, preserving the line, snapshot and version in the address. */
function forgetWanted(): void {
  if (wanted === null) return;
  wanted = null;
  const url = new URL(window.location.href);
  url.searchParams.delete("run");
  url.searchParams.delete("stage");
  history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
}

/** Once the view is shown and the runs are listed (`runs`, null until they are; `listed`: whether the computer at a place
 *  has listed its own, before which a run missing there is only not read yet): picks the run the address
 *  names, if no newer user selection has superseded it, and drops it from the address; true when it picked one,
 *  for the desktop to show the Runs page over the one remembered (a phone opens the run itself, state/phone.ts). */
export function pickWanted(runs: readonly PaperRun[] | null, listed: (place: Place) => boolean): boolean {
  if (wanted === null || runs === null || !hasView()) return false;
  const run = runs.find((r) => runKey(r) === wanted);
  if (!run && !listed(placeOf(wanted).machine)) return false;
  forgetWanted();
  if (!run) return false;
  chooseRun(run);
  if (address.get("stage") === "backtest") restoreStage("backtest");
  return true;
}
